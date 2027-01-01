# V1R1 distribution tape filename research

## Sources and evidence

The available V1R1 distribution image has 117 named IBM sections (352
physical tape-mark-delimited sections, including the final empty section),
9,900 physical records, 231,325,328 payload bytes and no marked errors or
gaps. All 117 named sections have matching observed and declared block counts.
The image lacks an explicit SIMH EOM marker. These are capture observations,
not proof of an original IBM distribution image or a successful restore.

* IBM SC41-9993-02, *Central Site Distribution Guide*, V2R3 (Nov 1993),
  section on distribution media and Appendix A, Figure A-1, supplies a
  filename-to-component catalog for **V2R3** (5738 rather than 5728 and a
  different numeric suffix scheme). It documents QFILEIML/QFILEMCD/QFILEIPL/
  QFILEIN and the user-profile and device-configuration labels, and shows
  separate install, library, language MRI and folder files.
* IBM SC41-0036-02, *Basic Backup and Recovery Guide*, corroborates the
  LIC, user-profile and configuration file meanings.
* IBM REDP0042, *AS/400 CISC System Builder*, product/support ordering
  table (printed pp. 120–121), identifies the 5728 product numbers.
* IBM SC41-9878-00, *Licensed Programs and New Release Installation Guide*
  (V2, 1991), installation displays identify OS/400 option families and
  language 2924 as English.
* V1R1 file labels and CP037 strings in captured payloads were independently
  compared to the later table. Component and suffix associations are
  **inferred**, not a decoded save-stream schema. No original media,
  extracted contents or manual pages are included.

## Observed groups (sequences, not raw section numbers)

| Sequences | Labels / families | Interpretation |
|---|---|---|
| 1–4 | QFILEIML, QFILEMCD, QFILEIPL, QFILEIN | Bootstrap, LIC, installation code |
| 5–9 | QFILE, QSYS, QSS1.L2924.A00–A02 | Base system and English MRI; QFILE exact purpose unresolved |
| 10–13 | QFILEUPR, QFILEIOC, QGPL.L2924, QUSRSYS.L2924 | Profiles, device configuration, general/system libraries |
| 14–17 | Q5728CB1.A00–A01, QCB1.L2924.A00–A01 | COBOL/400 QLBL |
| 18–21 | Q5728CB1.B00–B01, QCB1.L2924.B00–B01 | COBOL/400 #COBLIB (System/36 support) |
| 22–25 | Q5728CB1.C00–C01, QCB1.L2924.C00–C01 | COBOL/400 QCBL |
| 26–27 | Q5728DCT.A00–A01 | Dictionaries QDCT |
| 28–31 | Q5728DS1.A00–A01, QDS1.L2924.A00–A01 | Business Graphics Utility QBGU |
| 32–35 | Q5728PC1.A00–A01, QPC1.L2924.A00–A01 | PC Support QIWS |
| 36–41 | Q5728PC1.B00–B02, QPC1.L2924.B00–B02 | PC Support QIWSFS, QDOC |
| 42–47 | Q5728PC1.C00–C02, QPC1.L2924.C00–C02 | PC Support QIWSFD, QDOC |
| 48–51 | Q5728PW1.A00–A01, QPW1.L2924.A00–A01 | Application Development Tools QPDA |
| 52–55 | Q5728QU1.A00–A01, QQU1.L2924.A00–A01 | Query QQRYLIB |
| 56–59 | Q5728RG1.A00–A01, QRG1.L2924.A00–A01 | RPG/400 QRPG |
| 60–63 | Q5728RG1.B00–B01, QRG1.L2924.B00–B01 | RPG/400 #RPGLIB, System/36 support |
| 64–72 | Q5728SS1.B00–B03, QSS1.L2924.B00–B04 | OS/400 extended base, QGDDM, QQALIB, QDOC |
| 73–76 | Q5728SS1.C00–C01, QSS1.L2924.C00–C01 | Online information/help QHLPSYS |
| 77–80 | Q5728SS1.D00–D01, QSS1.L2924.D00–D01 | Online education QSDE |
| 81–84 | Q5728SS1.E00–E01, QSS1.L2924.E00–E01 | S/36 and S/38 migration QMGU |
| 85–108 | Q5728SS1.F00–F11, QSS1.L2924.F00–F11 | S/36 environment QSSP, QS36PRC and related components |
| 109–112 | Q5728SS1.G00–G01, QSS1.L2924.G00–G01 | S/38 environment QSYS38 |
| 113–117 | Q5728WP1.A00–A01, QWP1.L2924.A00–A02 | AS/400 Office QOFC and QDOC folder/profile stream |

The B-group COBOL files contain #COBLIB references. The later IBM table
identifies #COBLIB with COBOL option 1, QLBL with base, QCBL with option 2.
That is useful corroboration but does not establish that V1R1 suffixes are
identical to V2R3 option numbers. Similarly, the final Office file contains
QDOC and profile-folder identifiers, distinct from the two QOFC program and
two language-library components. PC Support B02 and C02, and OS/400 MRI
B04, also contain QDOC identifiers. Office recovery may require more than
the last five files; do not substitute every QDOC-containing file
indiscriminately.

Often the small 00 file precedes a much larger 01 file, consistent with
install-control versus library roles in later media. Exceptions exist,
especially PC Support and OS/400 options with multiple libraries and
folder files. A label match is not sufficient evidence that two saved
streams are interchangeable; actual install ordering, dependencies and
release compatibility need verification in a disposable VM.

The mapping intentionally keeps the raw labels. All 117 observed names are
covered, but inferred descriptions must not be promoted to verified binary
decoders. More exact V1R1 primary documentation, especially a V1 edition
of the Central Site Distribution Guide, would be valuable.
