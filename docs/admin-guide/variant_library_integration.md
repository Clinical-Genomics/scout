# Variant Library integration

Variant Library is a GRCh38 variant classification app. When configured, the SNV variant page shows two
buttons for users of selected institutes:

- **Classify with Variant Library** opens `<URL>/classify/<variant>`.
- **View in Variant Library** opens `<URL>/variants/<variant>`.

`<variant>` is the canonical identifier `chr{chromosome}-{position}-{ref}-{alt}`, for example
`chr7-140753336-A-T`, built from the variant's coordinates; the mitochondrial chromosome is `chrM`.

# Configuration

Add to your Scout Python config file:

```python
VARIANT_LIBRARY_URL = "https://variant-library.example.com"
VARIANT_LIBRARY_INSTITUTES = ["cust002"]
```

The buttons are shown only when the URL is set, the variant's institute is listed, and the variant
can be named in Variant Library: an SNV or small INDEL of a case on genome build **GRCh38**, with
ACGT alleles of at most 50 bases. Variant Library only classifies a variant whose identifier is
exactly its own left-aligned form, so a variant that is not normalized in the VCF may be refused there.
