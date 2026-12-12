# gazette-awards Specification

## Purpose

Turns the supplier tables of the Diário Oficial's award acts (EDITAL DE ADJUDICAÇÃO) into structured records, so who won what and for how much can be queried exactly and cited back to the act it came from.

## Requirements

### Requirement: Award records per supplier
When an ingested act has award tables that parse cleanly, the system SHALL store one award record per supplier block, holding the supplier name, the supplier's CNPJ, the declared supplier total ("VALOR EMPRESA") and the act it came from.

#### Scenario: Act with two winning suppliers
- **WHEN** an EDITAL DE ADJUDICAÇÃO lists two supplier blocks, ALFA COMERCIAL AGRICOLA LTDA (CNPJ 26.348.501/0001-57, VALOR EMPRESA R$ 53.718,50) and BETA ALIMENTOS LTDA - EPP
- **THEN** two award records exist for that act, one per supplier, and ALFA's record has total 53718.50

#### Scenario: Act without award tables
- **WHEN** an act has no award tables, such as a portaria or a decreto
- **THEN** no award record exists for that act

#### Scenario: Tables that do not parse cleanly
- **WHEN** an act has a table header but some supplier block has no rows, no name or no CNPJ
- **THEN** no award record exists for that act, and the act is still stored and searchable as before

### Requirement: Award items
The system SHALL store each awarded table row as an item of its supplier's award record, with lot number, item number, quantity, brand when printed, unit price and item total.

#### Scenario: Row with a brand
- **WHEN** a supplier block has the row `1 | 1 | 25,0000 | METALCASTY | 419,0000 | 10.475,00`
- **THEN** its award record has an item with lot 1, item 1, quantity 25, brand METALCASTY, unit price 419.00 and total 10475.00

#### Scenario: Row without a brand
- **WHEN** a supplier block has the row `4 | 4 | 10.600,0000 | 2,0600 | 21.836,00`
- **THEN** its award record has an item with lot 4, item 4, quantity 10600, no brand, unit price 2.06 and total 21836.00

### Requirement: Tender details on award records
Each award record SHALL carry the tender details printed at the top of its act when present: the tender modality and number (e.g. "Pregão Eletrônico", "0127/2026"), the process number, the object text and the buying body named at the end of the object. A detail that is not found SHALL be left empty, not guessed.

#### Scenario: Pregão and process on one line
- **WHEN** the act starts with `Pregão Eletrônico nº 0127/2026 - Processo nº 123742/2026` and `Objeto: Registro de preços para aquisição de hortifruti ..., para SECRETARIA MUNICIPAL DE EDUCAÇÃO.`
- **THEN** its award records have modality "Pregão Eletrônico", tender number "0127/2026", process number "123742/2026", the full object text and buying body "SECRETARIA MUNICIPAL DE EDUCAÇÃO"

#### Scenario: Pregão and process on separate lines
- **WHEN** the act has `Pregão Eletrônico nº 0112/2026` and `Processo nº 123080/2026` on separate lines
- **THEN** its award records have tender number "0112/2026" and process number "123080/2026"

#### Scenario: Object without a buying body
- **WHEN** the object text does not end with "para <body>"
- **THEN** the buying body is empty and the object text is stored in full

### Requirement: Signing date on award records
Each award record SHALL carry the date the act was signed, read from its closing line ("Ribeirão Preto, 09 de Novembro de 2026."), in addition to the edition's publication date reachable through the act. When no closing date is found, the signing date SHALL be empty.

#### Scenario: Closing line with a capitalized month
- **WHEN** the act's closing reads `Ribeirão Preto, 09 de Novembro de 2026.`
- **THEN** its award records have signing date 2026-11-09

#### Scenario: Closing line after the failed lots
- **WHEN** the tables are followed by `Lotes frustrados por não restar licitante(s) classificado(s): 31, 40` and then `Ribeirão Preto, 11 de Novembro de 2026.`
- **THEN** its award records have signing date 2026-11-11

#### Scenario: No closing date
- **WHEN** the act has no line matching `Ribeirão Preto, <day> de <month> de <year>`
- **THEN** its award records have no signing date

### Requirement: Price registration flag
Each award record SHALL say whether its tender is a price registration (*Registro de Preços*), in which the award sets maximum prices and quantities rather than a purchase. An award is a price registration when its object text starts with "Registro de preços", in any letter case.

#### Scenario: Price registration
- **WHEN** the object reads `Registro de Preços para aquisição de Mangueiras de incêndio (pipa), ...`
- **THEN** the award records are flagged as price registration

#### Scenario: Direct purchase
- **WHEN** the object reads `Aquisição de ferramentas para manutenção em tanques de armazenamento de água, ...`
- **THEN** the award records are not flagged as price registration

### Requirement: Every award figure is citable
Every award record and every item SHALL be linked to the act and the edition it came from, so any figure derived from them can be shown with the act's title, edition number, date and page.

#### Scenario: Citing a supplier total
- **WHEN** a query returns an award record
- **THEN** the act's title, the edition number, the publication date and the act's first page can be read through its link to the act

### Requirement: Comparable CNPJs
The system SHALL store each award's CNPJ as its 14 digits without punctuation, so the same company matches whatever punctuation the gazette printed.

#### Scenario: CNPJ printed with a typo label
- **WHEN** a supplier footer reads `CNP: 13.780.677/0001-31 Inscrição Estadual: ...`
- **THEN** the award record's CNPJ is `13780677000131`

### Requirement: No CPF in award records
Supplier names SHALL go through the same CPF masking as act text before they are stored, so an individual supplier's CPF never appears in an award record. The CNPJ root that starts a microempreendedor individual's (MEI) business name is a company ID and SHALL be kept as printed.

#### Scenario: Individual supplier with a CPF in the name
- **WHEN** a supplier name reads `JOÃO DA SILVA 123.456.789-09`
- **THEN** the stored supplier name is `JOÃO DA SILVA [CPF]`

#### Scenario: Individual supplier printed with the leading digits of the CPF
- **WHEN** a supplier name starts with the CNPJ root of an MEI, such as `60.265.452 RENAN VENANCIO DA CUNHA` with CNPJ `60.265.452/0001-27`
- **THEN** the stored supplier name is `60.265.452 RENAN VENANCIO DA CUNHA`, and the CNPJ is `60265452000127`

#### Scenario: MEI name with an unpunctuated CNPJ root
- **WHEN** a supplier name reads `53857005 LEANDRO BOFFO LOBO`
- **THEN** the stored supplier name is `53857005 LEANDRO BOFFO LOBO`

#### Scenario: Company name that starts with a number
- **WHEN** a company name starts with digits, such as `3M DO BRASIL LTDA`
- **THEN** the name is stored unchanged

### Requirement: Mismatched totals are kept and flagged
When a supplier's item totals do not add up to the declared "VALOR EMPRESA", the system SHALL still store the award and its items, and mark the award record as having mismatched totals.

#### Scenario: Items add up to a different value
- **WHEN** a supplier block's rows add up to R$ 1.000,00 and its VALOR EMPRESA says R$ 1.100,00
- **THEN** the award record has total 1100.00, its items add up to 1000.00, and it is marked as mismatched

#### Scenario: Items add up to the declared value
- **WHEN** a supplier block's rows add up to its VALOR EMPRESA
- **THEN** the award record is marked as matching

### Requirement: Awards follow their edition
Award records SHALL be written in the same transaction as their edition, acts and chunks, and SHALL be removed when that edition is removed or re-ingested.

#### Scenario: Re-ingesting an edition
- **WHEN** an edition that already has award records is ingested again with force
- **THEN** its old award records and items are gone and only the newly extracted ones exist, with no duplicates

#### Scenario: Ingestion of an edition fails
- **WHEN** storing an edition fails after its acts were inserted
- **THEN** none of that edition's award records are stored

### Requirement: Extraction outcome is observable
For every ingested act that has an award table header, the system SHALL record whether its award records were extracted or the extraction failed, and SHALL count the award records stored, so both can be followed over time on the ingestion dashboard.

#### Scenario: Act parsed
- **WHEN** an act with award tables is ingested and its records are extracted
- **THEN** the award-act counter grows by one with outcome `parsed` and the awards counter grows by the number of records stored

#### Scenario: Act failed
- **WHEN** an act with an award table header is ingested and produces no award records
- **THEN** the award-act counter grows by one with outcome `failed`, and the log names the act, its page and the reason

#### Scenario: Act without award tables
- **WHEN** an act with no award table header is ingested
- **THEN** neither counter changes

### Requirement: Extraction matches a golden set
The extraction SHALL be checked against hand-verified expected records for real award acts, field by field: supplier, CNPJ, modality, tender and process numbers, object, buyer, signing date, price registration flag, declared total, totals flag and every item.

#### Scenario: Golden acts extract as expected
- **WHEN** the unit tests run the extraction on the stored text of each golden act
- **THEN** every extracted record equals its expected record, and a difference names the act, the field and both values
