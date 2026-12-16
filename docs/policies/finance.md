# Synthetic NovaRetail Policy: Payment reconciliation

Use integer paise for financial reconciliation. Expected payment equals the total order-line quantity times selling price minus line discounts. Keep pending and failed payment amounts separate from successful collections. Subtract only completed refunds from successful collections to compute net cash collected.

Investigate differences using the order ID, payment ID, and return reference. Record a reconciliation exception rather than changing raw transaction data to make totals agree.
