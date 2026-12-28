# Contributing

The framework stays small on purpose. A change that adds a second way to say the same thing does not belong here.

## Run the tests

Python 3.10 or newer. No extra packages.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install .
python -m unittest discover -s tests -v
```

Without installing, `bin/initiatives` sets `PYTHONPATH` to `src`. Tests can also run as `PYTHONPATH=src python3 -m unittest discover -s tests -v`.

## What belongs in core

- The one record, the six statuses, order, one owner, one `waiting_on` phrase.
- Whose move, and the yellow / red clock (`stale_days`, default 14 and 30).
- The JSON store, the lock, and atomic writes.
- Bugs in those rules.

## What does not

Do not add dependency graphs or dependency types, lag, a critical path, baselines, percent complete, sub-steps, or a Kanban or Gantt model. Do not add a database, a network service, or a required third-party package.

Privacy stays in an owner hook supplied by the host. The core returns every record it has.

Adapters stay thin and read-only toward their source. A new adapter maps rows into items. It does not grow new fields on the record.

## Fixtures

Use invented names. Do not commit private records, real identifiers, or personal data.
