# Problem 1 – High-Precision Bond Pricing Engine

**Candidate Name:** Anjali Verma  
**Institution & Roll Identifier:** VIT Bhopal University | 23BAI10177  
**GitHub Repository Link:** [(https://github.com/Anj-code/yubi-bond-engine)]  
**Target Commit SHA:** a3183d45e4e42f5338c251715103d62ed5504c1c

## 1. Problem Definition

The objective is to develop a deterministic, high-precision bond pricing engine capable of handling fixed-rate bonds under different financial conventions. The system calculates clean price, dirty price, accrued interest, yield to maturity (YTM), and risk measures while maintaining numerical accuracy and reproducibility. It also supports market-data validation, batch pricing, and price-elasticity-of-demand analysis.

## 2. Solution Approach and Use Case

The application supports individual bond pricing through a dashboard or API and batch processing through JSON input. A user supplies bond terms, settlement date, coupon rate, frequency, day-count convention, and yield. Alternatively, the system can retrieve a stored yield using an instrument identifier, subject to market-data freshness validation.

The engine validates the inputs, constructs the coupon schedule, generates future cash flows, and calculates prices and risk metrics. The `/api/yield` endpoint solves for YTM when a quoted price is provided. Demand analysis accepts a user-supplied elasticity coefficient or estimates elasticity from historical price-quantity observations.

The implementation uses Python's `Decimal` arithmetic with a controlled 40-digit precision context instead of binary floating-point arithmetic. Unsupported stub schedules and callable-bond features are explicitly rejected rather than approximated. The current pricing model assumes a flat yield per bond rather than a complete term structure.

## 3. User Interface

The project includes a single-page dashboard in the `frontend/` directory. It provides a bond-terms form, pricing summary, risk indicators, sensitivity visualisation, demand analysis chart, and cash-flow table. Input validation errors are displayed at the relevant fields.

The frontend communicates with the FastAPI backend, keeping pricing calculations in the engine rather than duplicating financial logic in the browser.

## 4. System Architecture and Technical Approach

The core processing pipeline is organised into separate modules:

`day_count → schedule → cashflows → pricing → analytics/solver`

FastAPI provides HTTP endpoints, while the CLI supports command-line execution and demonstration workflows.

For periodic yield discounting, the pricing engine uses:

`PV_k = CF_k / (1 + y/m)^(w+k)`

where `y` is the annual yield, `m` is the coupon frequency, and `w` represents the remaining fraction of the current coupon period. Accrued interest is calculated using the applicable day-count convention. The analytics module calculates Macaulay duration, modified duration, convexity, DV01, and price sensitivity under yield shocks.

The discount-factor implementation uses logarithmic and multiplicative operations to reduce repeated exponentiation. YTM is calculated using a bracketed Newton approach to improve solver stability. Batch processing supports multiprocessing, although actual speedup depends on workload and available CPU resources.

## 5. Invariants, Concurrency and Edge Conditions

The engine enforces financial and numerical invariants, including price consistency, positive DV01 for supported sample bonds, principal repayment exactly once, and dirty price consistency with the present value of future cash flows. It also checks price-to-yield-to-price round trips and deterministic results.

Testing covers multiple day-count conventions and coupon frequencies, leap years, month-end dates, settlement on coupon dates, zero-coupon bonds, extreme yields, invalid numerical inputs, stale or future market data, and partial batch failures. Irregular stub schedules are rejected explicitly. A maximum schedule length of 1,200 cash flows prevents excessively large inputs from consuming unbounded resources.

## 6. Empirical Benchmarks and Performance

The project includes automated tests and a CLI demonstration for validating pricing behaviour. The latest verified test run on Python 3.11.9 completed with **445 passed and 2 skipped**.

The demonstration benchmark processed 1,200 bonds in approximately 0.25 seconds using one worker, equivalent to approximately 4,860 bonds per second. A 16-worker run processed the same workload in approximately 0.59 seconds. This indicates that multiprocessing overhead can exceed its benefits for smaller workloads. These figures are demonstration measurements, not a claim of guaranteed production throughput.

## 7. Trade-Off Analysis and Scalability Limits

The use of Decimal arithmetic prioritises precision and predictable financial calculations over the raw speed of floating-point operations. Rejecting unsupported features avoids silently producing approximate results. The current market-data store is in-memory and therefore intended for a single-process deployment.

For higher workloads, the system could be extended through distributed workers, a persistent shared market-data store such as Redis, and asynchronous batch queues. Any optimisation using floating-point pre-screening would require final Decimal-based validation before returning financial results.

## 8. Mandatory AI Assistance Audit Log

**Tools used:** Anthropic Claude for code generation and review; ChatGPT for debugging, technical explanations, and implementation review.

The development process identified and corrected several logic issues:

1. An earlier discounting implementation used the settlement-to-payment day-count fraction directly as the exponent. A par-bond validation exposed incorrect pricing. The implementation was revised to use the remaining coupon-period fraction and subsequent coupon periods.
2. A dirty-price invariant was initially tautological because clean price was derived directly from dirty price. Independent reference-pricer comparisons were introduced to provide a stronger validation.
3. A self-check performed calculations under Python's default Decimal context, producing misleading precision differences. A controlled Decimal context was introduced.
4. An unrestricted schedule length allowed extremely long bonds to consume excessive processing time. A 100-year and 1,200-cash-flow limit was introduced.
