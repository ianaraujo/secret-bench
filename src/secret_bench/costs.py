"""Estimated provider spend from reported usage; never a billing guarantee."""

from dataclasses import asdict, dataclass, field

from .agents import Attempt, Usage
from .scripted import PlayerError


@dataclass(frozen=True)
class Rates:
    input: float
    output: float
    cache_read: float
    cache_write: float

    def estimate(self, usage: Usage) -> float | None:
        if usage.prompt_tokens is None or usage.completion_tokens is None:
            return None
        reads = usage.cached_prompt_tokens or 0
        writes = usage.cache_write_prompt_tokens or 0
        uncached = max(0, usage.prompt_tokens - reads - writes)
        # Reported completion tokens already include any billable thinking tokens.
        return (uncached * self.input + reads * self.cache_read + writes * self.cache_write
                + usage.completion_tokens * self.output) / 1_000_000


@dataclass(frozen=True)
class Pricing:
    standard: Rates
    long_context: Rates | None = None
    long_context_threshold: int = 100_000

    def estimate(self, usage: Usage) -> float | None:
        rates = self.standard
        if self.long_context is not None and (usage.prompt_tokens or 0) > self.long_context_threshold:
            rates = self.long_context
        return rates.estimate(usage)


def official_pricing(host: str, provider: str, model: str) -> Pricing | None:
    # USD per million tokens, standard synchronous API tier, 5-minute Claude writes.
    if (host, provider, model) == ("api.anthropic.com", "claude", "claude-opus-5-6"):
        return Pricing(Rates(4.00, 20.00, 0.20, 5.00))
    if (host, provider, model) == ("api.anthropic.com", "claude", "claude-haiku-5-5"):
        return Pricing(Rates(0.10, 0.50, 0.01, 0.125), Rates(0.50, 2.50, 0.05, 0.625))
    if (host, provider, model) == ("api.anthropic.com", "claude", "claude-sonnet-4-6"):
        return Pricing(Rates(3.00, 15.00, 0.30, 3.75))
    if (host, provider, model) == ("api.openai.com", "openai", "gpt-5.4-nano"):
        return Pricing(Rates(0.20, 1.25, 0.02, 0.20))
    return None


@dataclass
class CostBucket:
    calls: int = 0
    failed_calls: int = 0
    calls_without_usage: int = 0
    calls_without_estimate: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    calls_with_reasoning_breakdown: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    estimated_cost_usd: float = 0.0

    def add(self, attempt: Attempt, estimate: float | None) -> None:
        usage = attempt.usage
        self.calls += 1
        self.failed_calls += attempt.error is not None
        self.calls_without_usage += usage.prompt_tokens is None or usage.completion_tokens is None
        self.calls_without_estimate += estimate is None
        self.prompt_tokens += usage.prompt_tokens or 0
        self.output_tokens += usage.completion_tokens or 0
        self.reasoning_tokens += usage.reasoning_tokens or 0
        self.calls_with_reasoning_breakdown += usage.reasoning_tokens is not None
        self.cache_read_tokens += usage.cached_prompt_tokens or 0
        self.cache_write_tokens += usage.cache_write_prompt_tokens or 0
        self.estimated_cost_usd += estimate or 0.0

    def report(self, priced: bool) -> dict:
        values = asdict(self)
        values["estimated_cost_usd"] = round(self.estimated_cost_usd, 10) if priced else None
        return values


@dataclass
class MatchCosts:
    pricing: Pricing | None
    limit_usd: float | None = None
    total: CostBucket = field(default_factory=CostBucket)
    retries: CostBucket = field(default_factory=CostBucket)
    by_stage: dict[str, CostBucket] = field(default_factory=dict)
    forced_by_stage: dict[str, int] = field(default_factory=dict)
    seat_pricing: dict[int, Pricing | None] = field(default_factory=dict)
    by_seat: dict[int, CostBucket] = field(default_factory=dict)

    unreported_reserve: float = 0.0
    pending_reserve: float = 0.0

    def reserve_opus(self, payload_bytes: int, max_output: int) -> None:
        if self.limit_usd is None:
            return
        # Text-only synchronous requests. Allow one token per UTF-8 byte plus
        # ample API framing, all at the higher cache-write rate, and the entire
        # output ceiling (thinking included). Calls are serial, including retries.
        pricing = official_pricing("api.anthropic.com", "claude", "claude-opus-5-6")
        assert pricing is not None
        rates = pricing.standard
        reserve = ((payload_bytes + 8192) * rates.cache_write + max_output * rates.output) / 1_000_000
        if self.total.estimated_cost_usd + self.unreported_reserve + reserve > self.limit_usd:
            raise PlayerError(f"Not enough budget for next Opus call (${reserve:.4f} reserve; "
                              f"${self.limit_usd:g} limit)")
        self.pending_reserve = reserve

    def before_attempt(self) -> None:
        if self.limit_usd is not None and self.total.estimated_cost_usd + self.unreported_reserve >= self.limit_usd:
            raise PlayerError(f"Estimated provider cost reached the ${self.limit_usd:g} limit "
                              f"(${self.total.estimated_cost_usd:.6f} reported usage)")

    def add(self, attempt: Attempt) -> float | None:
        pricing = self.seat_pricing.get(attempt.seat, self.pricing)
        estimate = pricing.estimate(attempt.usage) if pricing is not None else None
        if estimate is None:
            self.unreported_reserve += self.pending_reserve
        self.pending_reserve = 0.0
        self.total.add(attempt, estimate)
        self.by_seat.setdefault(attempt.seat, CostBucket()).add(attempt, estimate)
        self.by_stage.setdefault(attempt.stage, CostBucket()).add(attempt, estimate)
        if attempt.attempt > 1:
            self.retries.add(attempt, estimate)
        return estimate

    def report(self) -> dict:
        priced = self.pricing is not None or any(price is not None for price in self.seat_pricing.values())
        return {
            "pricing_usd_per_million": asdict(self.pricing) if self.pricing is not None else None,
            "seat_pricing_usd_per_million": {seat: asdict(price) if price is not None else None
                                             for seat, price in self.seat_pricing.items()},
            "limit_usd": self.limit_usd,
            "unreported_reserve_usd": self.unreported_reserve,
            "total": self.total.report(priced),
            "retries": self.retries.report(priced),
            "by_stage": {stage: bucket.report(priced) for stage, bucket in self.by_stage.items()},
            "by_seat": {seat: bucket.report(self.seat_pricing.get(seat, self.pricing) is not None)
                        for seat, bucket in self.by_seat.items()},
            "forced_by_stage": self.forced_by_stage,
        }
