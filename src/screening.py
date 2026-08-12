"""
Generic credit screening thresholds and diligence pointers.

This is the default path: a target company arrives for consideration, no
deal exists yet, no covenants have been negotiated, and the question is
simply which parts of the business need scrutiny before Nandan proceeds.
Nothing here is company specific.

Why this file is separate from profiles/:

profiles/ holds real negotiated term sheet numbers and is gitignored per
company for that reason. The thresholds below are ordinary credit
convention, carry no deal information, and are committed. That separation
is deliberate and load bearing: a covenant ceiling is a number Nandan
agreed with one counterparty, and reusing it as though it described the
market would both misjudge the next company and publish a real deal term.
Five of the thresholds below were already sitting in a company profile
marked "source": "convention", meaning they were never company specific
in the first place. They were only ever there because there was nowhere
else to put them. The rest are stated here for the first time.

None of these are supervisor approved yet. Screening makes them the
primary output rather than a secondary annotation, so the UI carries a
provisional note until that review happens. See PROVISIONAL_NOTE.

Ratio direction follows flagging._classify:
  "good_below"/"neutral_below"  for higher is worse (leverage, days)
  "bad_below"/"neutral_below"   for lower is worse (coverage, liquidity)
"""

PROVISIONAL_NOTE = (
    "Provisional thresholds, pending review. These are general credit "
    "conventions, not thresholds agreed for any specific company."
)

# Ratios computed and shown, but deliberately not scored good/neutral/bad.
# Each is either genuinely two sided or too sector dependent for a single
# cross sector cutoff to mean anything, and a wrong label on the primary
# screening output is worse than an honest blank.
UNCLASSIFIED_RATIOS = {
    "inventory_days": (
        "Not scored. Reasonable inventory days differ by an order of magnitude "
        "between a manufacturer, a trading business and a services business, so "
        "one cross sector cutoff would misfire more often than it helped. Read "
        "the value against the target's own sector and its prior year."
    ),
    "payable_days": (
        "Not scored. Long payable days can mean cheap supplier financing or it "
        "can mean the company is stretching suppliers under stress, and the "
        "ratio alone does not separate the two. Read it alongside liquidity and "
        "any supplier concentration."
    ),
    "cash_conversion_cycle": (
        "Not scored as a level, since it inherits the sector sensitivity of its "
        "inventory and payable components. The direction of travel is what "
        "screens well, and that is covered by the cycle lengthening trend flag."
    ),
}

SCREENING_THRESHOLDS = {
    # Leverage
    "debt_to_tnw": {
        "good_below": 1.5,
        "neutral_below": 2.5,
        "source": "convention",
    },
    "debt_to_ebitda": {
        "good_below": 2.5,
        "neutral_below": 4.0,
        "source": "convention",
    },
    "debt_to_assets": {
        "good_below": 0.5,
        "neutral_below": 0.7,
        "source": "convention",
    },

    # Coverage
    "interest_coverage": {
        "bad_below": 1.5,
        "neutral_below": 3.0,
        "source": "convention",
    },
    "dscr": {
        "bad_below": 1.2,
        "neutral_below": 1.5,
        "source": "convention",
    },

    # Liquidity
    "current_ratio": {
        "bad_below": 1.0,
        "neutral_below": 1.5,
        "source": "convention",
    },
    "quick_ratio": {
        "bad_below": 0.7,
        "neutral_below": 1.0,
        "source": "convention",
    },

    # Working capital cycle. inventory_days, payable_days and
    # cash_conversion_cycle are intentionally absent, see UNCLASSIFIED_RATIOS.
    "receivable_days": {
        "good_below": 45,
        "neutral_below": 75,
        "source": "convention",
    },

    # Profitability
    "ebitda_margin": {
        "bad_below": 0.05,
        "neutral_below": 0.10,
        "source": "convention",
    },
    "roce": {
        "bad_below": 0.08,
        "neutral_below": 0.15,
        "source": "convention",
    },
}

# Diligence pointers in generic screening language. These describe what to
# ask a target company for, not what a covenant requires, since at screening
# time no covenant exists. Deliberately phrased as the next question to ask
# rather than as a verdict.
SCREENING_POINTERS = {
    "debt_to_tnw": (
        "Leverage against tangible net worth is high for a first look. Ask for "
        "the debt schedule with maturities, and check whether any promoter "
        "funding is structured as debt rather than equity. Exclude related party "
        "receivables from tangible net worth before relying on this."
    ),
    "debt_to_ebitda": (
        "Debt relative to cash generation is elevated. Check EBITDA quality "
        "before trusting the multiple: look for one time gains, related party "
        "revenue, and costs that have been capitalised rather than expensed. "
        "Model the same debt against a 20 percent lower EBITDA."
    ),
    "debt_to_assets": (
        "A large share of the asset base is debt funded. Ask what the assets "
        "actually are and how they are valued, since asset backing only helps "
        "if the assets are realisable."
    ),
    "interest_coverage": (
        "Earnings cover interest thinly. Ask for the split of fixed against "
        "floating rate borrowing and test coverage at a 200 bps higher rate. "
        "Check the maturity ladder for anything needing refinancing soon."
    ),
    "dscr": (
        "Cash generation is close to what debt service requires, leaving little "
        "room for a weak year. Ask for the amortisation schedule and check "
        "whether repayments step up. Stress at 20 percent lower EBITDA."
    ),
    "current_ratio": (
        "Short term liquidity is tight. Ask what is falling due in the next 90 "
        "days and what supplier credit terms actually are in practice, as "
        "opposed to on paper."
    ),
    "quick_ratio": (
        "Liquidity outside inventory is weak, meaning short term obligations "
        "depend on selling stock. Ask for inventory ageing and any recent write "
        "downs before treating current assets as available."
    ),
    "receivable_days": (
        "Collections are slower than is typical. Ask for an ageing breakdown and "
        "the top five customers by balance, and check the provisioning policy for "
        "doubtful debts."
    ),
    "ebitda_margin": (
        "Operating margin is thin, so small cost movements swing profitability. "
        "Ask which costs are fixed against variable, and whether pricing power "
        "has been tested recently."
    ),
    "roce": (
        "Return on capital employed is low relative to what capital costs. Ask "
        "what the incremental returns on recent investment have been, since a "
        "low blended return can hide either a legacy drag or a weak core."
    ),
    "cash_conversion_cycle": (
        "The working capital cycle is lengthening. Check whether this is being "
        "funded by drawing more on working capital lines, and look at receivable "
        "ageing and inventory ageing separately rather than through the net cycle."
    ),
    "revenue_vs_receivables": (
        "Receivables are growing faster than revenue, which suggests growth is "
        "being funded by extending credit to customers. Ask for collection "
        "history on the largest accounts and check whether credit terms were "
        "loosened to win volume."
    ),
    "revenue_vs_cfo": (
        "Revenue is growing but operating cash is not following. Ask what "
        "absorbed the difference, whether revenue recognition changed, and "
        "whether related party revenue grew as a share of the total."
    ),
    "tangible_net_worth": (
        "Tangible net worth is negative, so intangibles and goodwill exceed "
        "equity. Ask what drove it, whether accumulated losses or write downs, "
        "and treat any leverage ratio measured against tangible equity as "
        "uninformative until resolved."
    ),
}
