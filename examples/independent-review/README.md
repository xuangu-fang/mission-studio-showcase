# Submit a delayed-review policy on real Earth-observation data

Choose whether to spend the first delivery slot on one product review. The reviewer can disagree with either of the two people who later score your deliveries. This offline exercise uses 195 geographically separated Dynamic World sites from the completed H1 study.

Download and extract the public kit to an empty directory. It contains all data and code used below. Python 3.9 or newer is sufficient. [Download the policy kit](https://xuangu-fang.github.io/mission-studio-showcase/reports/independent-review-policy.zip) · [Interactive case replay](https://xuangu-fang.github.io/mission-studio-showcase/reports/reviewers.html)

```sh
python3 -S reference_policy.py --data data --out my-run
python3 -S reviewer_policy.py commit --queue data/holdout-free.json --submission my-run/paid-plan.json --out my-run/paid-commit.json
python3 -S reviewer_policy.py commit --queue data/holdout-free.json --submission my-run/free-plan.json --out my-run/free-commit.json
python3 -S reviewer_policy.py score --queue data/holdout-free.json --archive data/holdout-archive.json --paid-commit my-run/paid-commit.json --free-commit my-run/free-commit.json --out my-run/score.json
python3 -S -m unittest -v test_contract
```

To verify every data and code digest and rerun the released example, run `python3 -S verify_package.py --package /path/to/independent-review-policy.zip`. The verifier starts in a new directory and places the held-out archive there only after both plans have been committed.

The score includes submitted, free-comparator and same-order masked outcomes. Each has orders, fees, deliveries, both graders’ verdict counts and mean utility. Each contrast also has signed site counts, a site-level interval and the paired numerator in twentieths of a utility unit. Open `my-run/score.json` for the individual site ledgers. The package manifest holds dataset and code SHA-256 values and the expected example summary.

## Implement your own rule

Use the fit split to learn a rule and the development split to select it. Your program reads only the holdout free queue at submission time. Produce a JSON document with schema `h1-community-submission/1`, the queue’s canonical `queue_sha256`, and a `sites` object containing one action record for every anonymous site. The example’s `paid-plan.json` and `free-plan.json` are complete templates. The public `commit(queue, submission)` function receives only these two documents. A queue digest is the SHA-256 of UTF-8 JSON serialized with sorted keys, no extra whitespace, Unicode preserved and finite numbers. The Python reference implements this operation as `checksum`.

```json
{
  "query": 3,
  "if_low":  [false, false, false, true, false, false, false, false],
  "if_high": [false, false, true,  true, false, false, false, false]
}
```

The eight flags give the products released on slots 1–8, in order. `query` is either `null` or an integer from 3 to 8. A paid query consumes slot 1 and costs 0.10 utility units. The service returns only its pass/fail opinion about that target, first available in slot 3. A no-purchase plan must give the same actions on both branches. A paid plan must leave slot 1 empty on both branches and decide slot 2 identically on both. A submitter can use the reading for any subsequent product. The original H1 decision model and the reference example update only the checked target.

Commit the separate free comparator before opening the holdout archive. Same-order masking preserves the submitted order, fee and every action already identical on both branches. For a slot that depends on the reading, it takes the precommitted free action. A paid model with a different no-reading fallback can commit that separate no-purchase plan before evaluation, then supply its receipt with `score --masked-default-commit FILE`. This changes only the masked comparator. The comparators supplied with an external submission should be described with its results. Receipts detect edits to the queue or a plan. The already-open archive is downloadable, so the interface supports retrospective replay and cannot certify that a contributor has never inspected it.

## Data card

| Split | Sites | Products | Files |
| --- | ---: | ---: | --- |
| Fit | 68 | 544 | `data/fit-free.json`, `data/fit-archive.json` |
| Development | 39 | 312 | `data/development-free.json`, `data/development-archive.json` |
| Holdout | 88 | 704 | `data/holdout-free.json`, `data/holdout-archive.json` |

The source authors’ independent validation tiles supplied the candidate sites. These fit/development/holdout names concern this downstream decision experiment. The original H1 sampling used a 100 km geographic separation and required three separate source markups. Each task has eight 1.2 km × 1.2 km blocks from the bottom two rows of the central 4 × 4 grid. The units are historical locations, with one mission batch per location. The source, label system and map product are shared across these splits.

The free JSON names all 35 fields in each product vector. They describe valid map coverage, areas assigned to each of nine top classes, mean probability for each class, summaries of maximum confidence, the gap between the two largest probabilities and normalized entropy, and the fraction of adjacent labels that differ. For a site `context` repeats these 35 summaries over the central 480 × 480 map pixels and adds three spherical location components and sine/cosine of the annual acquisition phase. Vector order within `local` encodes product position. Values come from the released map probabilities and public metadata. Location components can be inverted to recover the site location to the precision of the numbers. The split-local site codes remove the original site and reviewer identifiers and do not provide geographic anonymity.

The archive records three verdict vectors, one for the designated service provider and one each for external graders A and B. The code assignments are local to a site. A verdict of `passes` requires at least 50% evaluable area and at least 80% agreement between mapped and independently marked classes on evaluable pixels. `insufficient_coverage` and `insufficient_accuracy` distinguish the two failure modes. Unmarked pixels and cloud marks do not supply a reference land-cover class. Version 1.1 retains source zero values during alignment. This correction was recorded before the H1 test graders were opened. The initial protocol is `06e6607` and the amendment is `c5fe526`.

A correct delivery earns 1, an unaccepted delivery costs 2 and abstention earns 0 for each external grader. The fee is deducted once after averaging their opinions, including when both disapprove. Coverage is deliveries divided by all eight opportunities per site. The fee and slot delay are research service assumptions. The provider does not grade its own answer in either policy comparison. This kit contains derived features and categorical judgments, without underlying imagery or original personnel identifiers.

## Reference policy

The example fits five equal-width bins of mean map confidence. In each bin it estimates an external pass rate using both external graders, before the answer and conditional on the provider giving a no or a yes. Each estimate starts with one pseudo-pass and one pseudo-failure. The development set determines the free release threshold from the fixed grid in `reference_policy.py`. The heuristic considers buying only when the first product would be withheld, the two possible answers lead to different actions for the checked product and its free rate lies within a development-selected band around the release threshold. It chooses the nearest such product, breaking ties by the earlier deadline. A no-purchase setting is eligible. The two selected settings and all development scores are saved.

The example selects a free threshold of 2/3 and a purchase band of 0.10. On the holdout sites it buys 21 times and delivers 134 of 704 products. Its free comparator delivers 144. Mean utility is 0.28864 per site with purchases and 0.34091 without. The paired difference is −0.05227 [−0.12955, +0.02273]. Against the same 21 orders with answers masked the difference is −0.02841 [−0.10227, +0.04545]. Both are 95% intervals over whole sites.

This is a newly written submission example. The original H1 calibrated policy used a different model and obtained −0.02386 utility units per site relative to its own development-selected free comparator, with a 95% paired site interval of [−0.21366, +0.14205]. A separate accounting check fed the historically committed actions through this public scorer. It recovered the original calibrated, free and same-order masked net utility at each of 88 sites. That check used the original paid model’s own no-reading fallback for masking. The historical model and its action submissions are outside this kit. The example scorer uses 10,000 paired site resamples from Python’s standard-library random generator with seed 20261201 and linearly interpolated percentiles. The original study used NumPy draws.

## Data attribution and changes

- Christopher F. Brown and coauthors released *Dynamic World Test Tiles*. The Dynamic World project involved Google, National Geographic Society and the World Resources Institute. The free vectors in this kit summarize the source probabilities and public metadata. [Brown et al. probability tiles, CC BY 4.0](https://zenodo.org/records/4766508) · [Dynamic World paper](https://doi.org/10.1038/s41597-022-01307-4)
- Alexander M. Tait, Steven P. Brumby, Samantha Brooks Hyde, Joseph Mazzariello and Melanie Corcoran (2021) released *Dynamic World training dataset for global land use and land cover categorization of satellite imagery*. National Geographic Society produced this dataset for the Dynamic World Project in partnership with Google and the World Resources Institute. The Gordon and Betty Moore Foundation provided part of the development funding. The three categorical vectors here derive from the individual expert markups. [Tait et al. archive and attribution, CC BY 4.0](https://doi.pangaea.de/10.1594/PANGAEA.933475)

The derived feature and judgment files retain Creative Commons Attribution 4.0. The geographic split, block summaries, quality contract, role assignment and simulated acquisition costs are downstream study choices. The data licence applies to the data files. [CC BY 4.0 terms](https://creativecommons.org/licenses/by/4.0/)
