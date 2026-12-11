# Error Taxonomy for Customer Invoices

Each error type has a level (1-3), a detection rule based on the reference data,
a recipe for the generator, and a source. Sources are filled in during the literature review.

Business rules (used by generator, baseline and agent)

These rules are fixed. The generator, the validation functions and the agent's checks all use exactly the same logic.

Discount tiers: none = 0%, silver = 5%, gold = 10%. The discount applies to the list price of every line.
Expected unit price = the contract's special price if the product has one, otherwise list price x (1 - contract discount)
Tax rate per line: if the customer's tax_status is "reverse_charge", the rate is 0% and the invoice must show the note "Reverse charge". Otherwise the product's tax_rate applies.
Expected line net = quantity x expected unit price. Tax is calculated per line and rounded to 2 decimals. Gross = net + tax.
Due date = invoice date + payment_terms_days.
Every invoice must contain an order ID. The order must exist, belong to the invoiced customer, and its products and quantities must match the invoice.

## Level 1: single lookup or calculation

### E1 Missing mandatory field
- Description: a required invoice detail is absent (invoice date, invoice number, customer VAT ID, customer address, payment terms)
- Detected with: fixed checklist of mandatory fields
- Generator recipe: remove one field from the invoice, rotating through the fields
- Truth entry: type, name of the missing field


### E2 Calculation error
- Description: a line total, the net total or the gross total does not add up
- Detected with: recomputation (quantity x unit price, sum of lines, net + tax)
- Generator recipe: change the total of one line or the final total by a small amount
- Truth entry: type, location (line number or total), expected value, found value


### E3 Wrong unit price
- Description: unit price differs from the price list
- Detected with: products.json (unit_price)
- Generator recipe: change one line's unit price by 10-30% and recompute that line, so the invoice stays internally consistent
- Truth entry: type, line number, expected price, found price


### E4 Wrong tax rate
- Description: tax rate differs from the product's rate
- Detected with: products.json (tax_rate)
- Generator recipe: replace the rate on one line (19% instead of 7%) and recompute the tax
- Truth entry: type, line number, expected rate, found rate


### E5 Customer data mismatch
- Description: name, address 
- Detected with: customers.json
- Generator recipe: change one character group in the VAT ID or swap in another city or street
- Truth entry: type, field, expected value, found value


### E6 Deviating payment terms
- Description: stated payment terms differ from the customer's agreed terms
- Detected with: customers.json (payment_terms_days)
- Generator recipe: replace the terms (14 days instead of 30) and update the due date to match
- Truth entry: type, expected days, found days


### E7 Duplicate invoice
- Description: the same order is invoiced twice, possibly under a different invoice number
- Detected with: log of previously processed invoices (order ID, items, amounts)
- Generator recipe: copy an existing invoice, give it a new number and date
- Truth entry: type, ID of the original invoice


## Level 2: two hops across sources

### E8 Order belongs to a different customer
- Description: the invoice names customer A, but the referenced order belongs to customer B
- Lookup chain: invoice order ID -> order record -> order's customer_id -> compare with the invoiced customer
- Why two hops: the invoice alone looks fine. The error only appears when the order is opened and its customer is compared
- Example: an invoice for Berlin Maschinenbau GmbH (C001) refers to order O002, which belongs to Nordic Tools AB (C002)
- Generator recipe: take a correct invoice and replace the customer block with another customer
- Truth entry: type, order ID, expected customer, found customer, lookup chain


### E9 Discount not applied or wrong
- Description: the price does not reflect the customer's discount tier
- Lookup chain: invoice customer → contract → discount or special price → list price → expected unit price.
- Example: Nordic Tools AB (gold, 10%) buys the technical manual (list price 24.00). The expected unit price is 21.60. The invoice shows 24.00, so the discount is missing
- Generator recipe: bill the list price instead of the discounted price, or apply another tier's percentage
- Truth entry: type, line number, expected price, found price, lookup chain

## E10 Tax status error
- Description: the tax treatment does not match the customer's tax status
- Lookup chain: invoice customer -> tax_status -> required treatment (0% and reverse-charge note, or the product's rate)
- Example: order O002 for Nordic Tools AB (reverse charge). The invoice adds 7% and 19% VAT, which is wrong. The opposite also counts: a domestic - customer billed at 0%
- Generator recipe: add VAT to a reverse-charge customer, or remove it for a domestic customer
- Truth entry: type, expected treatment, found treatment, lookup chain

## Level 3: three or more hops with a conditional path

### E11 Quantity or product differs from the order (total checked through the full chain)
- Description: the invoice bills a different quantity or product than the order. To say how wrong the invoice is, the system must rebuild the correct total from the order, the customer and the price list
- Lookup chain: invoice order ID -> order lines -> customer -> discount tier and tax_status -> product list prices and tax rates -> expected net, tax and gross -> compare with the invoice
- Example, order O002 for Nordic Tools AB (gold, reverse charge):
      - Expected: 5 x 21.60 = 108.00 and 40 x 8.10 = 324.00, net 432.00, tax 0.00, gross 432.00
      - The invoice bills 50 cable ties instead of 40: 108.00 + 405.00 = 513.00
      - Price and tax are both correct, so only the order lookup finds the error. Overbilled by 81.00
- Combined cases (about half of the level 3 invoices): two errors at once, e.g. quantity too high and VAT added to a reverse-charge customer. The correct total depends on all lookups together
- Generator recipe: change one line's quantity (or swap a product), recompute the invoice consistently, and optionally add E9 or E10 on top
- Truth entry: type, expected gross, found gross, difference, lookup chain

## Not covered (no data available)
Delivery dates, goods receipts and handwritten or scanned documents are out of scope.

