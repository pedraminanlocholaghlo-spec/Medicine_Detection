# Persian test images (dataset/persian_test)

This folder is reserved for **REAL photos of Persian medicine boxes** provided
by the project owner. Nothing here is generated or synthetic.

Expected workflow:
1. Drop real photos here (JPG/PNG, any resolution; phones are fine).
2. For photos of medicines that ARE in `labels.csv`, add a row to
   `dataset/annotations/labels_fa.csv` (same format: `image_name,medicine_label`).
3. For photos of medicines that are NOT in `labels.csv` (correct answer:
   UNKNOWN), add them to `dataset/annotations/negatives_fa.csv`.
4. Confirm or correct the Persian aliases in
   `dataset/annotations/aliases_proposed.csv` and move confirmed rows into
   `dataset/annotations/aliases.csv` (header `alias,medicine_label`).

Notes:
- Two real photos already exist elsewhere in the repo and were used for the
  Phase 1 verification: `dataset/images/test1.jpg` (Amoxcill 500 / AMOXICILLIN,
  Persian print visible but not machine-readable) and `dataset/images/test2.jpg`
  (Metromax 250 / METRONIDAZOLE; Persian read as متروماكس / مترونتدازول).
- Synthetic Persian images live separately in `dataset/synthetic_fa/` and are
  never counted as evaluation accuracy.
