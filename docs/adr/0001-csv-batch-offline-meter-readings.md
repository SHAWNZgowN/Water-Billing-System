# Use CSV Batch Import for Offline Meter Readings

The MVP will support offline meter reading through route CSV export, offline entry using an Android spreadsheet app, and later validated CSV import. This deliberately avoids a live synchronization engine and conflict-resolution system while field connectivity and device conditions are still unknown; the import preserves the source file, uploader, timestamp, and original readings for traceability.

**Consequences**: The workflow is simpler to build and operate, but readings and photos are not immediately visible to the office and offline photo capture is deferred.
