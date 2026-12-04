# Focus-group codebook

This codebook structured the data extraction sheet used to analyse the two focus groups (paper, Section 4.3).
No verbatim transcripts were produced. The first author listened to the audio recording of each session and
entered the relevant statements in the extraction sheet. The recordings and the filled-in sheet are not shared,
to protect participant confidentiality.

## Unit of analysis

A *statement* is a contribution by one participant, or an exchange between participants, that addresses one
question of the discussion protocol (paper, Appendix A) or one evaluation metric. Each statement is recorded once
per metric it addresses.

## Extraction sheet columns

| Column | Content |
|---|---|
| Group | FG1 or FG2 |
| Participant | Anonymised participant ID within the group (P1–P4) |
| Question | Protocol question (Q1–Q8, Appendix A) that prompted the statement |
| Metric | M1–M4 (see below) |
| Polarity | Evidence or counter-evidence |
| Concept | Short label of the key concept (e.g., "simplicity", "restricts engineers") |
| TD types | Debt types the participant considers addressed (Metric 3 only; see the TD-type codes) |
| Note | Paraphrase of the statement |

## Codes

### Evaluation metrics

| Code | Metric | Assign when the statement concerns… |
|---|---|---|
| M1 | Usefulness | benefits or drawbacks of the framework as a whole (e.g., simplicity, reporting, reusability, overhead) |
| M2 | Control of workarounds | whether the framework prevents, reduces, or fails to control engineering workarounds |
| M3 | Control of technical debt | which types of TD the framework could or could not address |
| M4 | Business suitability | the organisations, domains, or contexts for which the framework is (not) suitable |

### Polarity

| Code | Assign when the statement… |
|---|---|
| Evidence | supports the framework's utility on the metric |
| Counter-evidence | questions or limits the framework's utility on the metric, or names a risk or cost |

### TD types (Metric 3)

Participants' terms are mapped to the TD types of Rios et al. (2018). Environment debt is kept as a separate code to
preserve participants' terminology, although the taxonomy subsumes it under infrastructure debt.

| Code | Type | Example participant terms |
|---|---|---|
| INF | Infrastructure debt | infrastructure, topology, provisioning |
| VER | Versioning debt | versioning, version history, releases of the blueprint |
| ENV | Environment debt | environment drift, dev/test/prod inconsistency |
| DOC | Documentation debt | documentation, self-documenting configuration |
| REQ | Requirements debt | requirements, misinterpretation by stakeholders |
| ARC | Architecture debt | architecture, modular topology |
| DES | Design debt | design, design–implementation back-and-forth |
| PEO | People debt | knowledge loss, staff turnover, continuity |
| TST | Test debt | testing, test environments |
| SEC | Security debt | security, credentials, hardening |
| MNT | Maintenance debt | maintenance, upkeep |

Each participant is counted at most once per TD type, so the maximum count per type is eight (paper, Fig. 5).
