# Reproducing the case study

Extract the source ZIP. From the folder containing `README.md`, run the commands below with Python 3.12. They use the standard library and only local files.

```sh
python reproduce.py
python reproduce.py --examples
python simulate.py examples/return.json
python -m unittest discover -s tests -q
```

The first command verifies **18 cancellation, 108 complex, 72 full-task and 96 acceptance records**. It replays stored events for the first batch and saved tool calls for the other three, compares the final order database, trace and operation-score hashes to those taken from the original records, and checks the termination counts. Nine interrupted sessions are included through their last saved business event. This reproduces the business consequences of past model actions. Generating a new answer from a model is a separate experiment.

The second command prints the revised controlled comparisons used on the page. The third runs an editable transaction: change the proposed item IDs in a copy of the example, then inspect what the customer sees, whether anything was written, and how the process was scored. The last command runs the regression suite. If Windows provides the Python launcher rather than a `python` command, replace `python` with `py -3.12`.

The [batch index](evidence/batches.json) identifies each original experiment. Each replay row includes the original filename and SHA-256; the [selected evidence index](evidence/sources.json) also lists the checksums of the public case excerpts. Business inputs come from synthetic orders and the pinned retail subset of tau2-bench. Customer communication assessments retain their original source: the owner judged the lamp statement and an AI reviewer later flagged the wording in record 039.
