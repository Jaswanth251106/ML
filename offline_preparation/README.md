# offline_preparation

Offline, stdlib-only (Python) building blocks prepared while collection runs. They read only small, finalized files
or fixtures; they never open `data/checkpoints/`, never send a request and never write outside their own output
argument. Nothing here is a verified milestone deliverable: status REVIEW PENDING. They complement, not replace,
`level4_labels`, `level4_geography`, `level4_features` and `model3_classification`.

Tests: `.venv\Scripts\python.exe -B -m unittest discover -s offline_preparation/tests -t . -v`
