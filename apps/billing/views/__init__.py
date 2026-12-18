"""Workflow-oriented request handlers for apps.billing.

Handlers are grouped by workflow:

- ``auth``: JWT token obtain/refresh/blacklist views and plumber connectivity smoke check.
- ``submission``: plumber meter-reading submission handler.
- ``images``: permission-checked meter image streaming.
- ``history``: Meter Reader reading-history list/detail and the readings collection.
- ``worklist``: Meter Reader route worklist list/detail.
- ``billing_reads``: authenticated smoke, bill statement, and account read queries.
- ``payments``: payment posting view set and printable payment receipt.

Import callables and classes explicitly from their owning module.
"""
