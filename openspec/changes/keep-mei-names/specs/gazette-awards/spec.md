# Spec Delta

## MODIFIED Requirements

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
