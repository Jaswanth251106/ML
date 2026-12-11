# Handoff Report — Level 6: Google Colab demo notebook

## 1. Summary
- **Milestone ID:** Level 6 of the operator roadmap, "Google Colab demo notebook". It is a demo of the Level 5 package (M12). It is not a new model.
- **Responsible session:** Claude Code implementation session. The same session implemented Levels 2–5. It verifies none of them.
- **Role:** implementation
- **Date and time:** 2026-12-11, about 14:35–15:05 IST (+05:30). Bundle generated at 14:52:29.
- **Authorization:** the operator approved Level 6 on 2026-12-11.
  - Conditions: no network requests from the project code, and no retraining or change to the model.
- **Resulting status: DONE — REVIEW PENDING.**
- **Model unchanged:**
  - `model.joblib` SHA-256 is `816469d8…a58b`, the Level 5 value.
  - `metadata.json` and `MODEL_CARD.md` are copied byte for byte (tested).

## 2. What was built
| Path | What |
|---|---|
| `model3_classification/src/h12_level6_demo.py` | Three commands: `bundle`, `notebook` and `check`. |
| | `bundle`: refuses to run if the model hash differs from `metadata.json`; copies the model files; writes the metric CSVs from the committed Level 4 JSON; copies the figures; picks the sample rows; copies the needed source files; writes the manifest; zips the bundle. |
| | `notebook`: generates the notebook. Cell ids are fixed, so regenerating it gives identical bytes. |
| | `check`: compares the executed notebook's printed metrics with `FINAL_MODEL_REPORT.md`, and its 30 predictions with the repository's `predict.py`. |
| `demo_bundle/` (git-ignored) and `demo_bundle.zip` (committed) | 343,185 bytes, SHA-256 `461e0db45cf6a74888b8c113462974737c11464c52973d94fd83635314fd6d1d`. |
| `notebooks/aquaviz_model3_demo.ipynb` | The Colab notebook, without outputs. |
| `notebooks/aquaviz_model3_demo.executed.ipynb` | The copy executed locally with nbconvert. |
| `model3_classification/tests/test_h12_level6.py` | 7 tests: bundle rules, zip and manifest integrity, notebook structure. |
| `config/requirements_ml.txt`, `.gitignore` | Pins for nbconvert and ipykernel. `/demo_bundle/` is ignored; `demo_bundle.zip` is unignored. |

### Bundle contents (`demo_bundle/manifest.json` lists the SHA-256 of every file)
| File | Bytes | SHA-256 |
|---|---:|---|
| `model.joblib` | 193,770 | `816469d8b4e87110d41932994f357d993715920715713114ed33baf2a4bda58b` |
| `metadata.json` | 17,128 | `901582e60cb744b41226807325101d6651b8afd5fa9e09efbc798108f4c5c91d` |
| `MODEL_CARD.md` | 7,078 | `e549cd45973162c807969fd2d1371749d09ec0fab6b2194eeb06aa785c053602` |
| `reports/final_model_metrics.csv` | 773 | `1caa2c545d103f95974bac5a27835d988c4c0554c86e435e4e1d814d04cce68d` |
| `reports/final_model_confusion.csv` | 555 | `b5c5082ebf788b87f7ec55d307d9b12eae00dac4f0185109fd784034df5c9ee5` |
| `reports/level4_test2025_metrics.csv` | 39,589 | `970c3ac059b82509dbe6e407bab61ef9e2f334a30f91364feadc02b993049e3f` |
| `reports/level4_cv_metrics.csv` | 4,559 | `26e261dbeb9dd76d82b33a5e699783282d1da40710ebba70d4f3986cdb60d521` |
| `figures/confusion_model.png` | 16,804 | `f40bf44175a8264ba2c7df4fcc92b9563a56e3b3dd02b91999ae44deedda2cd2` |
| `figures/confusion_persistence.png` | 17,552 | `6262740de8b28eca4e27726990a86020e0ca0b76eb00fb93b295525cf0d4a146` |
| `figures/confusion_state_majority.png` | 18,124 | `477b69b645ab4ba30bf33564794cced12a96bb74888677517ec3744116c44e07` |
| `figures/confusion_majority.png` | 18,107 | `82f445304a91c678969eb2770911188175e94df8dd4804d028e90c4d75867685` |
| `figures/feature_importance.png` | 49,224 | `3cece76c18003b707a0eb1dfd6b244bfca2c3573f296e8767eeba808d4fa327e` |
| `sample_rows.csv` | 4,337 | `cc1cf85ac0fd130b5ef89fb3a93213430d5bd2c50b8a0594e515f6336ad2a2d9` |
| `code/model3_classification/src/predict.py` | 11,288 | `58a8bc888b47a00fe7142fc4770fd4f9a20a23e717ccc06f2dde9f13116aca53` |
| `code/model3_classification/src/h12_level4.py` | 28,165 | `e414356a04b0b1ff48138aadf1507726cd29c9442389218c965773c7a78596c6` |
| `code/model3_classification/src/h12_level3.py` | 24,158 | `c8633afa47aa70baac6440a9ac1aee9c95fa185a985bbd077c3fa141da239ea4` |
| `code/offline_preparation/modeling/{gates,metrics,splits}.py` and four `__init__.py` | | listed in the manifest |

- **Sample rows:** 30 BLOCK-years from the MANUAL_GE2 table.
  - Up to 4 per (state, official category) group; Rajasthan Over-Exploited has 6.
  - Columns: block name, district name, state, block and district LGD codes, target year, the 16 features, true label. Block and district names come from the step2_v2 label snapshot.
  - No raw readings, station IDs, coordinates or checkpoint files (enforced by the builder and the tests).
  - **All 30 are training rows of the published model**, so the notebook labels their predictions "in-sample".
- **Why a `code/` folder?** The model's ordinal wrapper is a project class (`h12_level4.OrdinalClassifier`), and joblib needs that module to unpickle it.
  - The notebook imports the repository's `predict.py` unchanged from `code/`.
  - So Colab predictions use the same code as the API. `check` confirms 30/30 identical predictions and probabilities to 6 decimals.

## 3. Notebook cells (brief items a–i)
| Cell | Content |
|---|---|
| top | **One configuration cell**: `BUNDLE_SOURCE` (Drive path, https URL or local path), `WORK_DIR` and `SAMPLE_INDEX`. Environment variables override it for local runs. |
| (a) | Introduction: the task, the H12 window, and the 4 GEC-2015 categories (stage-of-extraction bands); not-official disclaimer. |
| (b) | Installs the exact versions from `metadata.json`: scikit-learn 1.10.0, NumPy 2.5.5, SciPy 1.18.1, joblib 1.6.0. |
| | pandas 3.1.2 comes from the bundle manifest, because `metadata.json` has no pandas field. Level 5 metadata was not changed. |
| | It installs only what differs. After installing it stops and asks for a runtime restart, because NumPy and scikit-learn cannot be reloaded in a running kernel. |
| (c) | Downloads the zip, or mounts Drive and opens it; unpacks it; checks every file against `manifest.json`. |
| (d) | Checks the model SHA-256 against `metadata.json`. **It stops with a clear `STOP:` message if they differ.** It also compares library versions and loads `predict.Classifier`, which checks the hash and the class order again. |
| (e) | Results table: model vs persistence, state-majority and majority, read from `final_model_metrics.csv`. Also the development CV summary from `level4_cv_metrics.csv`. |
| (f) | Confusion-matrix PNGs (model, persistence, state-majority), the feature-importance PNG, and the model confusion table from CSV. |
| (g) | `SAMPLE_INDEX` variable, plus an ipywidgets dropdown where available (Colab). Shows the prediction and its 4 probabilities with bars, the warnings, and a table of all 30 samples. |
| (h) | A sample row with its groundwater depths removed → `ABSTAIN_INSUFFICIENT_DATA`, with the full JSON output. |
| (i) | Limitations: persistence is better, few Critical rows, state confounding, pilot scope, no untouched test, upstream verification pending, not official. |

## 4. How to use it in Colab
1. **Upload the bundle:**
   - Get `demo_bundle.zip` from the repository root.
   - In Google Drive, create the folder `MyDrive/AquaViz/` and upload the zip there, so the path is `/content/drive/MyDrive/AquaViz/demo_bundle.zip` (the default in the configuration cell).
   - Do not unzip it; the notebook does that.
2. **Open the notebook:**
   - Go to https://colab.research.google.com → *File → Upload notebook* → choose `notebooks/aquaviz_model3_demo.ipynb`.
   - Or use *File → Open notebook → GitHub*, with the repository URL, if Colab can access it.
3. **Set the bundle location:** in the configuration cell, keep the Drive path or change `BUNDLE_SOURCE`. If the repository is public, the raw GitHub link of `demo_bundle.zip` also works: `https://github.com/<owner>/<repo>/raw/main/demo_bundle.zip`.
4. **Run it:**
   - Choose *Runtime → Run all*.
   - On the first run, cell (b) installs the pinned versions and stops. Choose *Runtime → Restart session*, then *Run all* again.
   - When Drive asks for permission, allow it.
5. **Explore:** change `SAMPLE_INDEX` (0–29) or use the dropdown in cell (g).

**Not tested here: running in Colab itself.** No network was used, so I could not check:
- whether those pinned versions install on Colab's Python version;
- the Drive mount;
- the dropdown.

If the pip install fails on Colab, the model can only be guaranteed with these exact versions. Cell (d) warns when the versions differ.

## 5. Checks performed and actual results
All checks ran under the network guard (`sitecustomize.py`).

| Check | Result |
|---|---|
| `nbconvert --to notebook --execute` (`.venv_ml`, bundle from `demo_bundle.zip`) | Ran every cell with no error; wrote `aquaviz_model3_demo.executed.ipynb`. Cell (b) installed nothing, because the versions already matched. |
| `h12_level6_demo check` | **16/16 metric values equal `FINAL_MODEL_REPORT.md`:** macro-F1, balanced accuracy, Critical recall and plain accuracy for model, persistence, state-majority and majority. **30/30 predictions equal the repository's `predict.py`.** The abstain output is present. `problems: []`. |
| Notebook's printed metrics | model 0.5583 / 0.5667 / 0.25 / 50/64 = 0.781; persistence 0.8607 / 0.8542 / 0.75 / 61/64 = 0.953; state-majority 0.4661 / 0.5000 / 0.00 / 54/64 = 0.844; majority 0.1923 / 0.2500 / 0.00 / 40/64 = 0.625 |
| **Tamper test:** bundle with one byte of `model.joblib` flipped and the manifest updated | Cell (d) stopped: `RuntimeError: STOP: model.joblib SHA-256 does not match metadata.json`. Temporary files deleted afterwards. |
| The check itself can fail | Two bugs in the checker's regexes reported mismatches while it was being written (a `majority` match inside `state_majority`, and a trailing full stop). Fixed. The notebook was correct both times. |
| `unittest discover -s model3_classification/tests` (`.venv_ml`) | Ran 52, **OK** |
| `unittest discover -s model3_classification/tests` (`.venv`) | Ran 52, OK (34 skipped) |
| Privacy scan of the executed notebook | No user, AppData or local project paths in the outputs. The bundle metadata has the OS name and the git head only. |

- **Network:** one pip install into `.venv_ml` of `nbconvert==7.18.0` and `ipykernel==7.4.0`, plus 40 dependencies. Step 4 of the brief needs them to execute the notebook in `.venv_ml`.
  - The brief's rule covers network requests from the project code. No project code makes any.
  - The pins are in `config/requirements_ml.txt`. ipywidgets is not installed; Colab provides it.
- **Jupyter folders:** the runtime, data, config and IPython folders were redirected into `logs/level6/` (git-ignored), so nothing was written outside the project.

## 6. Blockers and open items
1. **`verify_m0` flags the new files.**
   - Files: `demo_bundle/model.joblib`, the 5 bundle CSVs, and (as in Level 5) `models/model3_h12_v1/model.joblib` and `reports/level3_metrics.csv`.
   - Cause: M12 is NOT STARTED in `project.json`, and the verifier and `project.json` belong to the uncommitted ADR-0018 remediation. Same lock as Level 5 §6.1.
2. **A tracked file was deleted outside this session:** `AquaViz_Classification_Model_Teammate_Handoff.docx`, from the initial commit `8a32809`, is missing from the working copy.
   - This session did not delete it, and did not stage or commit the deletion.
   - It can be restored with `git restore AquaViz_Classification_Model_Teammate_Handoff.docx` if the deletion was not intended. That is the operator's decision.
3. **Colab itself is untested** (§4).
4. **Carried forward from Level 5:** the open M9–M12 status lines, the Level 4 verification fixes, the `.venv_ml` exemption in `verify_m0`, the missing `$RKM3CNG`, and the uncommitted ADR-0018 remediation.

## 7. Next recommended action
- **Independent verification:**
  - re-run `bundle`, `notebook`, nbconvert and `check`;
  - compare the manifest hashes. The zip hash changes on a rebuild only through the manifest's `generated` time;
  - run the notebook once in Colab.

## 8. Changes requiring independent review
- `model3_classification/src/h12_level6_demo.py`, SHA-256 `9447da52…7b78`.
- `model3_classification/tests/test_h12_level6.py`, SHA-256 `0e0ae1ae…984e`.
- `notebooks/aquaviz_model3_demo.ipynb`, SHA-256 `02a6946d…a7a`.
- `notebooks/aquaviz_model3_demo.executed.ipynb`, SHA-256 `82199e6a…cb48`.
- `demo_bundle.zip`, SHA-256 `461e0db4…6d1d`.
- `config/requirements_ml.txt`.
- `.gitignore`.
- This handoff.
