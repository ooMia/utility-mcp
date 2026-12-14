# Offline observation conversion

The v3 converter accepts versioned v1 and v2 measurement stores. It
creates a consistent archive, converts completed calls and verifies the
staged result. The [running server](measurement.md) uses the same conversion and verification steps on first opening a supported legacy file. Use the commands below to rehearse an upgrade on a copy.

Use a disposable copy or an explicitly selected legacy input. Quiesce
the writer before establishing a final cutover archive. The backup API
can capture committed WAL data while a source is readable. Keep the
archive and staging databases offline and keep their companion files in
the same working set.

```bash
backup=$(mktemp -d)
uv run --locked python -m utility_mcp.observation.migration archive \
  --source "$SOURCE" --archive "$backup/archive.sqlite"
uv run --locked python -m utility_mcp.observation.migration convert \
  --archive "$backup/archive.sqlite" --staging "$backup/converted.sqlite" --manifest "$backup/conversion.json"
uv run --locked python -m utility_mcp.observation.migration verify \
  --archive "$backup/archive.sqlite" --staging "$backup/converted.sqlite" --manifest "$backup/conversion.json"
```

Select fresh output paths. The archive preserves all known tables,
including incomplete calls and alias/rename history. Conversion keeps
the original TID and endpoint on completed records, derives stable
UUIDv7 IDs, registers distinct legacy sessions, and reports error-code
normalization. The JSON manifest and its `.ids.jsonl` companion
identify the archive, count and mapping evidence. The verify operation
compares complete observation fields, legacy session groups, mappings,
counts, hashes, and foreign-key integrity.

Exit 0 is successful completion of the selected offline action.
Exit 2 reports invalid arguments or invalid input data.
Exit 1 reports an I/O or database failure. Preserve the archive and use
fresh paths for retry. Treat any output without a successfully verified
manifest as incomplete. The conversion command publishes its manifest
after the other output files have been created. These commands prepare a
staged database. The operating database remains on its current path.

See [snapshot usage and recovery](observation-usage.md).
