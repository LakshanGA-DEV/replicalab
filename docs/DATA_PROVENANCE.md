# Data provenance

## The chain

Paper → evidence → methodology → data and code → configuration → protocol → environment → runs →
metrics → decision → audit → report.

The verification page lists every link with its checksum. A missing link is shown as missing, and the
report carries a notice.

| Record | Identified by |
|---|---|
| Paper | SHA-256 of the PDF, DOI, arXiv number and version |
| Value from the paper | Sentence, page, section, extractor version |
| Methodology | Version number, author, reason |
| Dataset | SHA-256, version, source, license, time |
| Code | Commit and SHA-256 of the archive |
| Configuration | SHA-256 of the canonical JSON |
| Protocol | SHA-256, version, lock time |
| Environment | Image digest, package versions, processor |
| Run | Seed, attempt, exit code, times, log |
| Metric value | Run, implementation version, number of rows |
| Decision | Engine version, protocol digest |
| Report | SHA-256 of the HTML and the PDF |

## Manifest

`GET /projects/{id}/verifications/{id}/manifest`, or the button on the verification page. It is JSON
with the field `schema: replicalab.manifest/1` and contains everything in the table above, the
deviations and references to all files. The project export contains one manifest per decision.

## Audit trail

Each event contains the digest of the previous one. Changing, removing or inserting an entry breaks
the chain at that point. "Check the chain" on the audit page recalculates it. Someone with write access
to the database could recalculate the whole chain. To notice that, keep the last digest elsewhere,
for example in an exported report.

## Licenses

The license of data and code is stored as stated by the source and sorted into open, restricted, read
the license, or unknown. This is a hint, not legal advice. Attribution texts are kept.
