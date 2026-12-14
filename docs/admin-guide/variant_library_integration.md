# Variant Library integration

Variant Library is a GRCh38 variant classification app. When configured, SNV and cancer variant pages show
two buttons for institutes that use it, next to the other database links (such as Franklin) in the
variant summary:

- **VL classify** opens `<URL>/classify/<variant>`.
- **VL view** opens `<URL>/variants/<variant>`.

`<variant>` is the canonical identifier `chr{chromosome}-{position}-{ref}-{alt}`, for example
`chr7-140753336-A-T`, built from the variant's coordinates; the mitochondrial chromosome is `chrM`.

# Configuration

Set the URL in the Scout server config, see the [server config](server.md#config):

```python
VARIANT_LIBRARY_URL = "https://variant-library.example.com"
```

An admin then turns on **Link variants to Variant Library** under Variant Library in the institute settings of
each institute that uses it. The setting is only shown when `VARIANT_LIBRARY_URL` is set.

The links are shown only when the institute has the setting on and the variant can be named in Variant
Library: an SNV or small INDEL of a case on genome build **GRCh38**, with alleles of A, C, G and T only (no N
or symbolic alleles), at most 50 bases long. Variant Library only classifies a variant whose identifier is
exactly its own left-aligned form, so a variant that is not normalized in the VCF may be refused there.
