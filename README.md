# Retail AI Reliability Workbench

**[Review the order](https://0x4649584d45.github.io/retail/)** · [中文案例](https://0x4649584d45.github.io/retail/?lang=zh) · [Try the item check](https://0x4649584d45.github.io/retail/#return-case) · [See the results](https://0x4649584d45.github.io/retail/#results)

[![Order S51: the agent said returned but the record only shows a request](docs/review.jpg)](https://0x4649584d45.github.io/retail/)

In a recorded simulation, a customer asked to return two desk lamps and keep the chair. The order system registered the request, but the assistant said the lamps “have been returned.” I asked for an immediate correction and chose to score the order action and the customer message separately. [Compare the reply with the order record](docs/evidence/098-return.json).

AI implemented the simulator, ran the experiments and drafted the initial reviews. **For offline use**, extract the source archive and open `docs/index.html` in a browser. For a code review, start with [the return confirmation](revised/returns.py) and [its tests](tests/test_revised_returns.py).

### Order approvals and customer updates

A separate, controlled example tests what approval means. A customer wants to return a headset and one charger. The proposed action selects a notebook in place of the headset. Compare what the customer sees, which items the system submits and how the audit scores the result. Then try the correct selection to see a legitimate return go through.

| Recorded model sessions on simulated orders | Sessions | Ended with a final message | API interruptions |
|---|---:|---:|---:|
| Cancellation | 18 | 18 | 0 |
| Complex requests | 108 | 104 | 4 |
| Full customer tasks | 72 | 68 | 4 |
| Eight fixed acceptance cases | 96 | 95 | 1 |
| **Total** | **294** | **285** | **9** |

On the eight acceptance cases, the two workflows had the same operation score in all 47 pairs in which both sessions finished. The revised checks and the handoff examples below are deterministic experiments. They have their own results; the recorded model scores retain the rules used at the time. The earlier 216 controlled replays include 24 valid controls. [Batch counts](docs/evidence/batches.json) · [full customer task](docs/evidence/complete-task.json) · [post-run note on an unsupported refund claim](docs/evidence/039-review.json).

### Reproduce locally

From the extracted repository root, use Python 3.12 (tested on 3.12.13; standard library only). On Windows use `py -3.12` in place of `python` if that is how your interpreter is installed.

```sh
python reproduce.py
python reproduce.py --examples
python simulate.py examples/return.json
python -m unittest discover -s tests -q
```

The first command replays the 294 saved business trajectories using the frozen simulation code, verifies the recorded operation scores and final states, and compares the revised examples to the evidence used by the website. The second prints the worked examples. The third runs an editable order: inspect each confirmation and tool result, then change a selection in a copy of the JSON file and try it again. The last command runs the regression suite. Python's standard library is sufficient, including offline.

In the missing-receipt example, the assistant checks the receipt and, if needed, the order itself. If either confirms the update, it tells the customer what it verified. If neither establishes the outcome, the example opens one review ticket and tells the customer the update is unconfirmed. This proposed policy prioritizes avoiding a duplicate change. A service with another authoritative source could check it before handing the case to a person.

### Contributions and sources

The project owner selected the retail use case, chose to ask for confirmation and continue when only consent was missing, required independent communication scoring, and judged the return overstatement to need immediate correction. AI assisted with implementation, execution, first-pass grading and presentation. The new review of the refund wording is an AI evidence assessment. The work uses synthetic orders and a pinned subset of Sierra Research’s tau2-bench retail data and rules; see [source attribution and license](THIRD_PARTY_NOTICES.md). The [reproduction notes](docs/reproduce.md) describe what is saved and how the comparison is verified.
