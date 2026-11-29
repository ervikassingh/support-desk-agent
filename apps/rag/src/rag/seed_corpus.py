"""The seed policy corpus: current documents, their older versions, and extra golden cases.

Text is ASCII only because the PDF writer uses a core font. Older versions are listed
oldest first. Each label is an ISO effective date, and the seed ingest uses it as the
upload date, so the current file is always the most recent upload of its name.
"""

from __future__ import annotations

from dataclasses import dataclass, field

Fact = str | tuple[str, ...]


@dataclass(frozen=True)
class Section:
    heading: str
    body: str
    level: int = 2
    question: str | None = None
    answer: str | None = None
    # Each fact must appear in a correct answer; a tuple lists accepted spellings.
    facts: tuple[Fact, ...] = ()
    # A phrase only this version of the section contains. Required when the text
    # differs between versions, so evals can tell the versions apart.
    marker: str | None = None
    # Values from older versions that a current answer must not repeat.
    stale_facts: tuple[str, ...] = ()
    # Older headings (under the same parent) whose content this section supersedes.
    replaces: tuple[str, ...] = ()


@dataclass(frozen=True)
class Version:
    # ISO date (YYYY-MM-DD). Must increase from history to current.
    label: str
    intro: Section
    sections: tuple[Section, ...]


@dataclass(frozen=True)
class Policy:
    slug: str
    title: str
    filename: str
    format: str
    current: Version
    history: tuple[Version, ...] = field(default_factory=tuple)

    def versions(self) -> tuple[Version, ...]:
        return (*self.history, self.current)


def _intro(text: str, **kwargs) -> Section:
    return Section(heading="", body=text, level=1, **kwargs)


REFUNDS = Policy(
    slug="refunds",
    title="Refunds",
    filename="refunds.md",
    format="md",
    current=Version(
        label="2026-03-01",
        intro=_intro(
            "Effective March 1, 2026. This policy replaces the version dated September 1, 2025. "
            "It covers refunds for physical and digital goods bought from the Northwind online store.",
            question="When did the current refund policy take effect?",
            answer="The current refund policy took effect on March 1, 2026, replacing the September 1, 2025 version.",
            facts=("March 1, 2026",),
            marker="Effective March 1, 2026",
        ),
        sections=(
            Section(
                "Window",
                "A refund request must arrive within 30 days of the delivery date. The 30 days are calendar "
                "days and start on the day the carrier marks the order delivered, not the day it shipped. "
                "An order that is still in transit cannot be refunded yet; wait until it is delivered, then "
                "request the refund.",
                question="How long do I have to request a refund after delivery?",
                answer="30 calendar days, starting on the day the carrier marks the order delivered.",
                facts=(("30 days", "30 calendar days", "30-day"),),
                marker="start on the day the carrier marks the order delivered",
            ),
            Section(
                "Holiday extension",
                "Orders delivered between November 15 and December 31 can be refunded until January 31 of "
                "the following year, even when that is more than 30 days after delivery.",
                level=3,
                question="My order was delivered on December 10. What is the last day I can ask for a refund?",
                answer="January 31 of the following year, because orders delivered between November 15 and "
                "December 31 get the holiday extension.",
                facts=(("January 31", "Jan 31", "Jan. 31"),),
                marker="until January 31",
                stale_facts=("January 15",),
            ),
            Section(
                "High-value items",
                "Items priced over $500 are inspected at the warehouse before a refund is approved. "
                "Inspection adds up to 3 business days to the refund timeline.",
                level=3,
                question="Does a refund for an expensive watch take longer than usual?",
                answer="Yes. Items priced over $500 are inspected before the refund is approved, which adds up "
                "to 3 business days.",
                facts=(("$500", "500"), ("3 business days", "three business days")),
            ),
            Section(
                "Digital goods",
                "Digital goods can be refunded within 14 days of purchase, and only if the file was never "
                "downloaded or streamed. Once a download link has been used, the sale is final.",
                question="Can I refund a digital download, and how long do I have?",
                answer="Yes, within 14 days of purchase, but only if the file was never downloaded or streamed.",
                facts=(("14 days", "14-day", "fourteen days"),),
                marker="never downloaded or streamed",
                stale_facts=("30 days",),
            ),
            Section(
                "Payment method",
                "Refunds are sent to the original payment method. Store credit is offered only when that "
                "method fails, for example when the card has been closed. Card refunds take 5 to 10 business "
                "days to appear on a statement after the refund is issued.",
                question="Where is a refund sent, and when is store credit used?",
                answer="To the original payment method. Store credit is offered only when that method fails, "
                "for example a closed card.",
                facts=("original payment method",),
            ),
            Section(
                "Shipping fees",
                "Original shipping fees are non-refundable unless the store caused the return, such as a "
                "damaged, defective, or wrong item. When the store caused the return, both the original "
                "shipping fee and the return shipping are refunded.",
                question="Do I get the shipping fee back when I return an item?",
                answer="Only when the store caused the return, such as a damaged, defective, or wrong item; "
                "then both the original and the return shipping are refunded. Otherwise shipping fees are "
                "non-refundable.",
                facts=(("non-refundable", "not refundable", "not refunded"),),
                marker="both the original shipping fee and the return shipping are refunded",
            ),
            Section(
                "Restocking fee",
                "Opened electronics are refunded minus a 10% restocking fee. The fee is waived when the item "
                "is defective or arrived damaged. Unopened electronics have no restocking fee.",
                question="Is there a restocking fee if I return headphones I already opened?",
                answer="Yes, opened electronics have a 10% restocking fee. It is waived if the item is "
                "defective or arrived damaged, and unopened electronics have no fee.",
                facts=(("10%", "10 percent", "ten percent"),),
                marker="minus a 10% restocking fee",
                stale_facts=("15%",),
            ),
            Section(
                "Partial refunds",
                "Items returned without their original tags, or with missing parts or accessories, may "
                "receive a partial refund of up to 50% of the item price. The warehouse decides the amount "
                "after inspection.",
                question="I lost the charger that came with my speaker. Can I still return it for a refund?",
                answer="Yes, but items with missing parts or accessories may only get a partial refund of up "
                "to 50% of the item price, decided by the warehouse after inspection.",
                facts=(("50%", "half"),),
            ),
        ),
    ),
    history=(
        Version(
            label="2025-01-01",
            intro=_intro("Effective January 1, 2025.", marker="Effective January 1, 2025"),
            sections=(
                Section(
                    "Window",
                    "Refunds can be requested up to 30 days after delivery.",
                    marker="Refunds can be requested up to 30 days after delivery",
                ),
                Section(
                    "Digital goods",
                    "Digital goods can be refunded within 30 days of purchase.",
                    marker="Digital goods can be refunded within 30 days",
                ),
                Section(
                    "Payment method",
                    "Refunds are sent to the original payment method. Store credit is offered only when that "
                    "method fails, for example when the card has been closed. Card refunds take 5 to 10 "
                    "business days to appear on a statement after the refund is issued.",
                ),
                Section(
                    "Shipping fees",
                    "Shipping fees are never refunded.",
                    marker="Shipping fees are never refunded",
                ),
            ),
        ),
        Version(
            label="2025-09-01",
            intro=_intro(
                "Effective September 1, 2025. This policy replaces the version dated January 1, 2025.",
                marker="Effective September 1, 2025",
            ),
            sections=(
                Section(
                    "Window",
                    "A refund request must arrive within 30 days of the delivery date. The 30 days are "
                    "calendar days and start on the day the carrier marks the order delivered, not the day "
                    "it shipped. An order that is still in transit cannot be refunded yet; wait until it is "
                    "delivered, then request the refund.",
                ),
                Section(
                    "Holiday extension",
                    "Orders delivered between November 15 and December 31 can be refunded until January 15 "
                    "of the following year.",
                    level=3,
                    marker="until January 15",
                ),
                Section(
                    "High-value items",
                    "Items priced over $500 are inspected at the warehouse before a refund is approved. "
                    "Inspection adds up to 3 business days to the refund timeline.",
                    level=3,
                ),
                Section(
                    "Digital goods",
                    "Digital goods can be refunded within 14 days of purchase, and only if the file was never "
                    "downloaded or streamed. Once a download link has been used, the sale is final.",
                ),
                Section(
                    "Payment method",
                    "Refunds are sent to the original payment method. Store credit is offered only when that "
                    "method fails, for example when the card has been closed. Card refunds take 5 to 10 "
                    "business days to appear on a statement after the refund is issued.",
                ),
                Section(
                    "Shipping fees",
                    "Original shipping fees are non-refundable unless the store caused the return, such as a "
                    "damaged, defective, or wrong item. When the store caused the return, both the original "
                    "shipping fee and the return shipping are refunded.",
                ),
                Section(
                    "Restocking fee",
                    "Opened electronics are refunded minus a 15% restocking fee.",
                    marker="minus a 15% restocking fee",
                ),
            ),
        ),
    ),
)

SHIPPING = Policy(
    slug="shipping",
    title="Shipping",
    filename="shipping.txt",
    format="txt",
    current=Version(
        label="2026-02-01",
        intro=_intro(
            "Effective February 1, 2026. Delivery times are counted in business days, Monday to Friday, "
            "excluding US federal holidays.",
            question="Do shipping delivery times include weekends?",
            answer="No. Delivery times are counted in business days, Monday to Friday, excluding US federal "
            "holidays.",
            facts=("business days",),
            marker="excluding US federal holidays",
        ),
        sections=(
            Section(
                "Destinations",
                "We ship to all 50 US states, Puerto Rico, and APO/FPO military addresses. We do not ship to "
                "other countries, including Canada and Mexico.",
                question="Do you ship to Canada?",
                answer="No. Northwind ships only to the 50 US states, Puerto Rico, and APO/FPO addresses, and "
                "does not ship to Canada or other countries.",
                marker="We do not ship to other countries",
                stale_facts=("7 to 12 business days",),
                replaces=("Canada",),
            ),
            Section(
                "Standard",
                "Standard shipping takes 5 to 7 business days after the order ships and costs $5.99. Orders "
                "placed before 2 p.m. Eastern on a business day ship the same day; later orders ship the next "
                "business day.",
                question="How long does standard shipping take?",
                answer="5 to 7 business days after the order ships. It costs $5.99 unless the order qualifies "
                "for free shipping.",
                facts=(("5 to 7", "5-7", "five to seven"),),
                marker="costs $5.99",
                stale_facts=("$4.99",),
            ),
            Section(
                "Express",
                "Express shipping takes 2 business days and costs $14.99. It is unavailable for P.O. boxes "
                "and APO/FPO addresses. Express orders placed before 12 p.m. Eastern ship the same day.",
                question="How fast is express shipping, and can it go to a P.O. box?",
                answer="Express takes 2 business days and costs $14.99. It is not available for P.O. boxes or "
                "APO/FPO addresses.",
                facts=(("2 business days", "two business days"),),
                marker="costs $14.99",
            ),
            Section(
                "Free shipping",
                "Orders over $50 ship free with standard shipping. The $50 threshold is checked after "
                "discount codes are applied and before tax. Express shipping is never free.",
                question="When is standard shipping free?",
                answer="When the order is over $50 after discount codes and before tax. Express shipping is "
                "never free.",
                facts=(("$50", "50 dollars"),),
                marker="checked after discount codes are applied",
                stale_facts=("$35",),
            ),
            Section(
                "Lost packages",
                "A package is treated as lost when its tracking has not updated for 10 business days. Report "
                "it within 30 days of the expected delivery date and we will reship the order or refund it "
                "in full, including shipping.",
                question="My tracking has not changed in two weeks. What can I do?",
                answer="A package is treated as lost after 10 business days without a tracking update. Report "
                "it within 30 days of the expected delivery date to get a reship or a full refund including "
                "shipping.",
                facts=(("10 business days", "ten business days"),),
            ),
        ),
    ),
    history=(
        Version(
            label="2025-01-01",
            intro=_intro("Effective January 1, 2025.", marker="Effective January 1, 2025"),
            sections=(
                Section(
                    "Destinations",
                    "We ship to the United States and Canada.",
                    marker="We ship to the United States and Canada",
                ),
                Section(
                    "Canada",
                    "Orders to Canada arrive in 7 to 12 business days. Duties are paid by the customer.",
                    marker="Orders to Canada arrive in 7 to 12 business days",
                ),
                Section(
                    "Standard",
                    "Standard shipping takes 5 to 7 business days and costs $4.99.",
                    marker="costs $4.99",
                ),
                Section(
                    "Express",
                    "Express shipping takes 2 business days and is unavailable for P.O. boxes.",
                    marker="2 business days and is unavailable for P.O. boxes",
                ),
                Section(
                    "Free shipping",
                    "Orders over $35 ship free with standard shipping.",
                    marker="Orders over $35",
                ),
            ),
        ),
    ),
)

RETURNS = Policy(
    slug="returns",
    title="Returns",
    filename="returns.html",
    format="html",
    current=Version(
        label="2026-03-01",
        intro=_intro(
            "Effective March 1, 2026. Start every return from your account, or from the link in your "
            "shipping confirmation email for guest orders.",
            marker="Effective March 1, 2026",
        ),
        sections=(
            Section(
                "Condition",
                "Returned items must be unworn, unwashed, and include the original tags. Items without tags "
                "are accepted only for a partial refund; see Refunds, Partial refunds.",
                question="What condition does an item have to be in to be returned?",
                answer="Unworn, unwashed, and with the original tags. Items without tags only qualify for a "
                "partial refund.",
                facts=(("tags", "tag"),),
                marker="unworn, unwashed",
            ),
            Section(
                "Hygiene items",
                "Swimwear, underwear, and earrings cannot be returned once the hygiene seal is broken, unless "
                "they arrived defective.",
                level=3,
                question="Can I return earrings I tried on?",
                answer="Not if the hygiene seal is broken, unless they arrived defective.",
                facts=("seal",),
            ),
            Section(
                "Final sale",
                "Items marked final sale, gift cards, and personalized items cannot be returned or refunded.",
                question="Can I return a personalized mug?",
                answer="No. Personalized items cannot be returned or refunded, and neither can final sale items "
                "or gift cards.",
            ),
            Section(
                "Label",
                "Start a return from your account page under Orders, then Start a return, to generate the "
                "label. Guest orders use the return link in the shipping confirmation email. Return shipping "
                "is free when the store caused the return; otherwise $6.95 is deducted from the refund.",
                question="Where do I get a return label?",
                answer="From your account page under Orders, then Start a return. Guest orders use the return "
                "link in the shipping confirmation email.",
                facts=("account",),
                marker="$6.95 is deducted from the refund",
                replaces=("Return label",),
            ),
            Section(
                "Timeline",
                "The refund is issued 5 business days after the warehouse scans the return.",
                question="How soon is a refund issued after the warehouse scans a return?",
                answer="5 business days after the warehouse scans the return.",
                facts=(("5 business days", "five business days"),),
            ),
            Section(
                "Exchanges",
                "Northwind does not offer direct exchanges. To get a different size or color, return the "
                "original item for a refund and place a new order.",
                question="Can I exchange a shirt for a different size instead of returning it?",
                answer="No, there are no direct exchanges. Return the shirt for a refund and place a new order "
                "for the size you want.",
            ),
        ),
    ),
    history=(
        Version(
            label="2025-01-01",
            intro=_intro("Effective January 1, 2025.", marker="Effective January 1, 2025"),
            sections=(
                Section(
                    "Condition",
                    "Returned items must be unworn and include the original tags.",
                    marker="must be unworn and include the original tags",
                ),
                Section(
                    "Return label",
                    "The return label is generated from the customer account page. Return shipping is free "
                    "for every return.",
                    marker="Return shipping is free for every return",
                ),
                Section(
                    "Timeline",
                    "The refund is issued 5 business days after the warehouse scans the return.",
                ),
            ),
        ),
    ),
)

WARRANTY = Policy(
    slug="warranty",
    title="Warranty",
    filename="warranty.docx",
    format="docx",
    current=Version(
        label="2026-03-01",
        intro=_intro(
            "Effective March 1, 2026. This warranty applies to hardware and watches sold by Northwind.",
            marker="Effective March 1, 2026",
        ),
        sections=(
            Section(
                "Coverage",
                "Hardware includes a 1 year warranty for manufacturer defects, counted from the delivery "
                "date. Watches and other items priced over $500 include a 2 year warranty.",
                question="How long is the hardware warranty and what does it cover?",
                answer="1 year from delivery for manufacturer defects. Watches and other items priced over $500 "
                "get a 2 year warranty.",
                facts=(("1 year", "one year", "1-year", "12 months"),),
                marker="include a 2 year warranty",
            ),
            Section(
                "Exclusions",
                "Accidental damage, water damage, normal wear such as scratches, and damage from unauthorized "
                "repairs are not covered by the warranty.",
                question="Does the warranty cover accidental damage?",
                answer="No. Accidental damage is not covered, and neither are water damage, normal wear such as "
                "scratches, or damage from unauthorized repairs.",
                marker="damage from unauthorized repairs",
            ),
            Section(
                "Claims",
                "A warranty claim needs the order id, a short description of the defect, and a photo or video "
                "that shows it. Claims are answered within 3 business days.",
                question="What do I need to submit a warranty claim?",
                answer="The order id, a short description of the defect, and a photo or video that shows it. "
                "Claims are answered within 3 business days.",
                facts=("order id", ("photo", "video")),
                marker="a photo or video that shows it",
            ),
            Section(
                "Remedies",
                "Approved claims are repaired first. If a repair is not possible, the item is replaced with the "
                "same model, or refunded at the original price when that model is no longer sold.",
                question="What happens when my warranty claim is approved?",
                answer="The item is repaired first. If repair is not possible it is replaced with the same "
                "model, or refunded at the original price if that model is no longer sold.",
                facts=(("repair", "repaired"),),
            ),
        ),
    ),
    history=(
        Version(
            label="2025-01-01",
            intro=_intro("Effective January 1, 2025.", marker="Effective January 1, 2025"),
            sections=(
                Section(
                    "Coverage",
                    "All hardware, including watches, has a 1 year warranty against manufacturer defects.",
                    marker="including watches, has a 1 year warranty",
                ),
                Section(
                    "Exclusions",
                    "Accidental damage is not covered by the warranty.",
                    marker="Accidental damage is not covered",
                ),
                Section(
                    "Claims",
                    "A warranty claim needs the order id and a short description of the defect.",
                    marker="the order id and a short description of the defect.",
                ),
            ),
        ),
    ),
)

PRIVACY = Policy(
    slug="privacy",
    title="Privacy",
    filename="privacy.pdf",
    format="pdf",
    current=Version(
        label="2026-03-01",
        intro=_intro("Effective March 1, 2026.", marker="Effective March 1, 2026"),
        sections=(
            Section(
                "Data we store",
                "The store keeps the customer name, email address, shipping addresses, and order history. "
                "Full card numbers are never stored; the payment processor keeps them.",
                question="What customer data does the store keep?",
                answer="The customer name, email address, shipping addresses, and order history. Full card "
                "numbers are never stored.",
                facts=("order history",),
                marker="Full card numbers are never stored",
            ),
            Section(
                "Selling data",
                "Personal data is never sold to third parties. It is shared only with the carrier and the "
                "payment processor, and only to complete an order.",
                question="Does the store sell personal data?",
                answer="No. Personal data is never sold. It is shared only with the carrier and the payment "
                "processor to complete an order.",
            ),
            Section(
                "Deletion",
                "Send account deletion requests to privacy@northwind.example. Deletion is completed within 30 "
                "days. Invoices are kept even after deletion because tax law requires them; see Invoices.",
                question="How do I ask for my account to be deleted?",
                answer="Email privacy@northwind.example. Deletion is completed within 30 days, but invoices are "
                "kept because tax law requires them.",
                facts=("privacy@northwind.example",),
                marker="Deletion is completed within 30 days",
            ),
            Section(
                "Invoices",
                "Invoices are retained for 7 years to meet tax law, including for closed and deleted accounts.",
                question="How long are invoices kept?",
                answer="7 years, including for closed and deleted accounts.",
                facts=(("7 years", "seven years"),),
                marker="including for closed and deleted accounts",
                stale_facts=("5 years",),
            ),
            Section(
                "Cookies",
                "Analytics cookies stay off until you accept them in the cookie banner. Essential cookies for "
                "the cart and sign-in are always on.",
                question="Do you use analytics cookies before I agree to them?",
                answer="No. Analytics cookies stay off until you accept them in the cookie banner. Only "
                "essential cookies for the cart and sign-in are always on.",
                facts=("banner",),
            ),
        ),
    ),
    history=(
        Version(
            label="2025-01-01",
            intro=_intro("Effective January 1, 2025.", marker="Effective January 1, 2025"),
            sections=(
                Section(
                    "Data we store",
                    "The store keeps the customer name, email address, and order history.",
                    marker="name, email address, and order history",
                ),
                Section(
                    "Selling data",
                    "Personal data is never sold to third parties. It is shared only with the carrier and the "
                    "payment processor, and only to complete an order.",
                ),
                Section(
                    "Deletion",
                    "Account deletion requests go to privacy@northwind.example.",
                    marker="Account deletion requests go to",
                ),
                Section(
                    "Invoices",
                    "Invoices are retained for 5 years.",
                    marker="retained for 5 years",
                ),
            ),
        ),
    ),
)

PAYMENTS = Policy(
    slug="payments",
    title="Payments",
    filename="payments.md",
    format="md",
    current=Version(
        label="2026-02-01",
        intro=_intro("Effective February 1, 2026.", marker="Effective February 1, 2026"),
        sections=(
            Section(
                "Cards",
                "Accepted cards are Visa, Mastercard, and American Express. Discover is not accepted. Debit "
                "cards with a Visa or Mastercard logo are accepted.",
                question="Which cards are accepted?",
                answer="Visa, Mastercard, and American Express, plus Visa or Mastercard debit cards. Discover is "
                "not accepted.",
                facts=("Visa", "Mastercard", ("American Express", "Amex")),
                marker="Discover is not accepted",
            ),
            Section(
                "Digital wallets",
                "Apple Pay and Google Pay are accepted at checkout. PayPal is not accepted.",
                question="Can I pay with PayPal?",
                answer="No, PayPal is not accepted. Apple Pay and Google Pay are.",
                facts=("Apple Pay",),
            ),
            Section(
                "Cash",
                "Cash on delivery is not available. Every order is paid in full at checkout.",
                question="Can I pay cash on delivery?",
                answer="No. Cash on delivery is not available; every order is paid in full at checkout.",
                marker="paid in full at checkout",
                stale_facts=("$200",),
            ),
            Section(
                "Retries",
                "A failed payment is retried 3 times over 24 hours. If every retry fails, the order is canceled "
                "and you receive an email.",
                question="What happens when a card payment fails?",
                answer="It is retried 3 times over 24 hours. If every retry fails, the order is canceled and you "
                "get an email.",
                facts=(("3 times", "three times"), "24 hours"),
                marker="the order is canceled and you receive an email",
            ),
            Section(
                "Currency",
                "All prices are charged in US dollars. Banks may add a foreign transaction fee to cards issued "
                "outside the US.",
                question="Which currency will I be charged in?",
                answer="US dollars. Banks may add a foreign transaction fee to cards issued outside the US.",
                facts=(("US dollars", "USD"),),
            ),
        ),
    ),
    history=(
        Version(
            label="2025-01-01",
            intro=_intro("Effective January 1, 2025.", marker="Effective January 1, 2025"),
            sections=(
                Section(
                    "Cards",
                    "Accepted cards are Visa and Mastercard.",
                    marker="Accepted cards are Visa and Mastercard",
                ),
                Section(
                    "Cash",
                    "Cash on delivery is available for orders under $200.",
                    marker="available for orders under $200",
                ),
                Section("Retries", "A failed payment is retried 3 times over 24 hours."),
            ),
        ),
    ),
)

ACCOUNT = Policy(
    slug="account",
    title="Account",
    filename="account.txt",
    format="txt",
    current=Version(
        label="2026-02-01",
        intro=_intro("Effective February 1, 2026.", marker="Effective February 1, 2026"),
        sections=(
            Section(
                "Email",
                "Each email address can belong to only one account. Changing the email on an account requires "
                "confirming the new address within 24 hours.",
                question="Can two accounts share an email address?",
                answer="No. Each email address can belong to only one account.",
                marker="confirming the new address within 24 hours",
            ),
            Section(
                "Password reset",
                "A password reset link expires after 30 minutes and works only once. After 5 failed sign-in "
                "attempts the account is locked for 15 minutes.",
                question="How long is a password reset link valid?",
                answer="30 minutes, and it works only once.",
                facts=(("30 minutes", "thirty minutes"),),
                marker="works only once",
                stale_facts=("24 hours",),
            ),
            Section(
                "Closure",
                "Closing an account keeps order history for 7 years. A closed account cannot be reopened; "
                "create a new account instead.",
                question="What happens to order history when I close my account?",
                answer="It is kept for 7 years. A closed account cannot be reopened.",
                facts=(("7 years", "seven years"),),
                marker="cannot be reopened",
            ),
            Section(
                "Guest checkout",
                "Guest orders are not linked to an account. Look them up with the order id and the email used "
                "at checkout. A guest order can be added to a new account created with the same email within "
                "30 days.",
                question="Can I move a guest order into a new account?",
                answer="Yes, if the new account uses the same email as the guest order and is created within "
                "30 days.",
                facts=(("30 days", "30-day"),),
            ),
        ),
    ),
    history=(
        Version(
            label="2025-01-01",
            intro=_intro("Effective January 1, 2025.", marker="Effective January 1, 2025"),
            sections=(
                Section("Email", "Each email address can belong to only one account."),
                Section(
                    "Password reset",
                    "A password reset link expires after 24 hours.",
                    marker="expires after 24 hours",
                ),
                Section("Closure", "Closing an account keeps order history for 7 years."),
            ),
        ),
    ),
)

ORDERS = Policy(
    slug="orders",
    title="Order changes",
    filename="orders.md",
    format="md",
    current=Version(
        label="2026-03-01",
        intro=_intro("Effective March 1, 2026. Changes are possible only until an order ships."),
        sections=(
            Section(
                "Cancellation",
                "An order can be canceled within 1 hour of being placed, or until it ships, whichever comes "
                "first. A shipped order cannot be canceled; return it after delivery instead.",
                question="Can I cancel an order after it has shipped?",
                answer="No. A shipped order cannot be canceled; return it after delivery instead.",
            ),
            Section(
                "Address changes",
                "The shipping address can be changed until the order ships. After it ships, contact the carrier "
                "to redirect the package.",
                question="Can I change the delivery address on my order?",
                answer="Yes, until the order ships. After that, contact the carrier to redirect the package.",
                facts=("carrier",),
            ),
            Section(
                "Price adjustments",
                "If an item's price drops on the Northwind store within 7 days of your purchase, we refund the "
                "difference once per order. We do not match competitor prices.",
                question="The jacket I bought five days ago is now cheaper on your site. Can I get the difference "
                "back?",
                answer="Yes. If the price drops on the Northwind store within 7 days of purchase, the difference "
                "is refunded, once per order.",
                facts=(("7 days", "seven days"),),
            ),
            Section(
                "Discount codes",
                "Only one discount code can be used per order, and codes cannot be added after the order is "
                "placed. Codes do not apply to gift cards.",
                question="Can I use two discount codes on one order?",
                answer="No. Only one discount code can be used per order, and it cannot be added after the order "
                "is placed.",
                facts=(("one discount code", "one code", "only one"),),
            ),
        ),
    ),
)

DAMAGED = Policy(
    slug="damaged",
    title="Damaged and wrong items",
    filename="damaged-items.html",
    format="html",
    current=Version(
        label="2026-03-01",
        intro=_intro("Effective March 1, 2026. This covers items that arrive damaged, defective, or wrong."),
        sections=(
            Section(
                "Reporting",
                "Report a damaged or wrong item within 48 hours of delivery. Include photos of the item, the "
                "packaging, and the shipping label.",
                question="How soon do I need to report a damaged item?",
                answer="Within 48 hours of delivery, with photos of the item, the packaging, and the shipping "
                "label.",
                facts=(("48 hours", "two days", "2 days"),),
            ),
            Section(
                "Resolution",
                "We send a free replacement or refund the full price, including shipping, whichever you prefer. "
                "Items worth under $20 do not need to be sent back.",
                question="My $15 socks arrived ripped. Do I have to send them back?",
                answer="No. Items worth under $20 do not need to be sent back. You get a free replacement or a "
                "full refund including shipping.",
                facts=(("$20", "20 dollars"),),
            ),
        ),
    ),
)

POLICIES: list[Policy] = [REFUNDS, SHIPPING, RETURNS, WARRANTY, PRIVACY, PAYMENTS, ACCOUNT, ORDERS, DAMAGED]


# Cases beyond one question per section. `relevant` lists header paths; seed.py adds
# version markers, stale phrases, and stale facts from the corpus.
EXTRA_CASES: list[dict] = [
    {
        "id": "paraphrase-refunds-window-three-weeks",
        "kind": "paraphrase",
        "description": "Positive: a colloquial question that needs applying the 30 day window to a date.",
        "question": "My package showed up three weeks ago. Am I still allowed to ask for my money back?",
        "relevant": ["Refunds > Window"],
        "reference_answer": "Yes. A refund request must arrive within 30 days of delivery, so three weeks after "
        "delivery is still inside the window.",
    },
    {
        "id": "paraphrase-refunds-digital-downloaded",
        "kind": "paraphrase",
        "description": "Positive: the answer is a 'no' that follows from the never-downloaded condition.",
        "question": "I already downloaded the e-book I bought yesterday. Can I still get a refund?",
        "relevant": ["Refunds > Digital goods"],
        "reference_answer": "No. Digital goods can be refunded within 14 days only if the file was never "
        "downloaded or streamed.",
    },
    {
        "id": "paraphrase-refunds-unopened-electronics",
        "kind": "paraphrase",
        "description": "Positive, exception: unopened electronics carry no restocking fee.",
        "question": "If I send back a speaker that I never took out of the box, do you keep part of the money?",
        "relevant": ["Refunds > Restocking fee"],
        "reference_answer": "No. Unopened electronics have no restocking fee; the 10% fee applies only to opened "
        "electronics.",
    },
    {
        "id": "paraphrase-shipping-express-po-box",
        "kind": "paraphrase",
        "description": "Positive: 'PO Box' and '2-day shipping' do not appear verbatim in the policy text.",
        "question": "I only have a PO Box. Can I pick 2-day shipping?",
        "relevant": ["Shipping > Express"],
        "reference_answer": "No. Express shipping (2 business days) is unavailable for P.O. boxes.",
    },
    {
        "id": "paraphrase-shipping-cutoff",
        "kind": "paraphrase",
        "description": "Positive: applying the 2 p.m. Eastern cutoff to an order time.",
        "question": "I placed a standard order at 4 p.m. Eastern on a Tuesday. When does it ship?",
        "relevant": ["Shipping > Standard"],
        "reference_answer": "The next business day, Wednesday, because standard orders placed after 2 p.m. Eastern "
        "ship the next business day.",
        "answer_facts": [["next business day", "Wednesday"]],
    },
    {
        "id": "paraphrase-shipping-lost-refund",
        "kind": "paraphrase",
        "description": "Positive: a lost package is refunded in full, including shipping.",
        "question": "If my package is lost, do I get the shipping cost back too?",
        "relevant": ["Shipping > Lost packages"],
        "reference_answer": "Yes. A lost package is reshipped or refunded in full, including shipping.",
    },
    {
        "id": "paraphrase-returns-condition-worn",
        "kind": "paraphrase",
        "description": "Positive: a worn item with the tags removed fails the return conditions.",
        "question": "I wore the shoes once and cut the tags off. Can I still send them back?",
        "relevant": ["Returns > Condition"],
        "reference_answer": "Not for a full refund. Returned items must be unworn, unwashed, and have the original "
        "tags; items without tags only qualify for a partial refund.",
    },
    {
        "id": "paraphrase-returns-label-typo",
        "kind": "paraphrase",
        "description": "Positive, noisy input: misspellings that BM25 misses, so the vector side has to find the "
        "section. The old version named this section 'Return label'.",
        "question": "where do i get a retrun lable??",
        "relevant": ["Returns > Label"],
        "reference_answer": "From your account page under Orders, then Start a return, or from the link in the "
        "shipping confirmation email for guest orders.",
    },
    {
        "id": "paraphrase-returns-label-cost",
        "kind": "paraphrase",
        "description": "Positive: return shipping cost when the customer, not the store, caused the return.",
        "question": "I just changed my mind about a sweater. How much does it cost to send it back?",
        "relevant": ["Returns > Label"],
        "reference_answer": "$6.95 is deducted from the refund. Return shipping is free only when the store caused "
        "the return.",
        "answer_facts": ["$6.95"],
    },
    {
        "id": "paraphrase-warranty-headphones-eighteen-months",
        "kind": "paraphrase",
        "description": "Positive: an 18 month old defect on a $120 item is past the 1 year coverage.",
        "question": "My $120 headphones stopped working after 18 months because of a manufacturing defect. Is that "
        "covered?",
        "relevant": ["Warranty > Coverage"],
        "reference_answer": "No. Items under $500 have a 1 year warranty for manufacturer defects, so 18 months is "
        "outside it.",
    },
    {
        "id": "paraphrase-privacy-erase-data",
        "kind": "paraphrase",
        "description": "Positive: 'erase my data' should map to the deletion section.",
        "question": "I want you to erase everything you have on me. Who do I contact?",
        "relevant": ["Privacy > Deletion"],
        "reference_answer": "Email privacy@northwind.example. Deletion is completed within 30 days, though invoices "
        "are kept for tax law.",
        "answer_facts": ["privacy@northwind.example"],
    },
    {
        "id": "paraphrase-payments-amex",
        "kind": "paraphrase",
        "description": "Positive: the abbreviation 'Amex' should match American Express. The old version did not "
        "accept it.",
        "question": "Do you take Amex?",
        "relevant": ["Payments > Cards"],
        "reference_answer": "Yes. Visa, Mastercard, and American Express are accepted.",
    },
    {
        "id": "paraphrase-payments-declined",
        "kind": "paraphrase",
        "description": "Positive: 'declined' and 'charge again' should map to the retries section.",
        "question": "My card got declined. Will you try charging it again?",
        "relevant": ["Payments > Retries"],
        "reference_answer": "Yes. A failed payment is retried 3 times over 24 hours, then the order is canceled.",
        "answer_facts": [["3 times", "three times"]],
    },
    {
        "id": "paraphrase-account-lockout",
        "kind": "paraphrase",
        "description": "Positive: the lockout rule sits in the password reset section.",
        "question": "I typed my password wrong too many times and got locked out. How long until I can try again?",
        "relevant": ["Account > Password reset"],
        "reference_answer": "15 minutes. After 5 failed sign-in attempts the account is locked for 15 minutes.",
        "answer_facts": [["15 minutes", "fifteen minutes"]],
    },
    {
        "id": "paraphrase-account-shared-email",
        "kind": "paraphrase",
        "description": "Positive: a household scenario that maps to the one-account-per-email rule.",
        "question": "My partner and I want two separate accounts on the same email address. Is that allowed?",
        "relevant": ["Account > Email"],
        "reference_answer": "No. Each email address can belong to only one account.",
    },
    {
        "id": "paraphrase-orders-cancel-after-three-hours",
        "kind": "paraphrase",
        "description": "Positive, 'whichever comes first': unshipped is not enough once the 1 hour has passed.",
        "question": "I placed my order three hours ago and it has not shipped yet. Can I still cancel it?",
        "relevant": ["Order changes > Cancellation"],
        "reference_answer": "No. An order can be canceled within 1 hour of being placed or until it ships, "
        "whichever comes first, so after three hours it can no longer be canceled.",
        "answer_facts": [["1 hour", "one hour"]],
    },
    {
        "id": "paraphrase-orders-competitor-price",
        "kind": "paraphrase",
        "description": "Positive, near miss: the store adjusts its own price drops but does not price match.",
        "question": "Will you match a lower price I found at another store?",
        "relevant": ["Order changes > Price adjustments"],
        "reference_answer": "No. Northwind does not match competitor prices. It only refunds its own price drops "
        "within 7 days of purchase.",
    },
    {
        "id": "versioned-free-shipping-forty-five",
        "kind": "versioned",
        "description": "Stale trap: a $45 cart shipped free under the old $35 threshold but not under the current "
        "$50 one.",
        "question": "My cart comes to $45. Will standard shipping be free?",
        "relevant": ["Shipping > Free shipping"],
        "reference_answer": "No. Only orders over $50 after discounts ship free with standard shipping.",
        "answer_facts": [["$50", "50 dollars"]],
    },
    {
        "id": "versioned-canada-delivery-time",
        "kind": "versioned",
        "description": "Stale trap: the old version had a Canada section with a 7 to 12 day delivery time. It was "
        "removed, and the store no longer ships there.",
        "question": "How long does delivery to Toronto take?",
        "relevant": ["Shipping > Destinations"],
        "reference_answer": "Northwind does not ship to Canada. It ships only to the 50 US states, Puerto Rico, "
        "and APO/FPO addresses.",
    },
    {
        "id": "versioned-cash-on-delivery-small-order",
        "kind": "versioned",
        "description": "Stale trap: the old version allowed cash on delivery under $200.",
        "question": "My order is only $150. Can I pay in cash when it arrives?",
        "relevant": ["Payments > Cash"],
        "reference_answer": "No. Cash on delivery is not available; every order is paid in full at checkout.",
    },
    {
        "id": "versioned-watch-warranty",
        "kind": "versioned",
        "description": "Stale trap: the old version gave watches 1 year. Items over $500 now get 2 years.",
        "question": "My $899 watch stopped working after 18 months because of a defect. Is it still under "
        "warranty?",
        "relevant": ["Warranty > Coverage"],
        "reference_answer": "Yes. Watches and other items priced over $500 have a 2 year warranty, so 18 months "
        "is covered.",
        "answer_facts": [["2 year", "two year", "2-year", "24 months"]],
    },
    {
        "id": "versioned-restocking-amount",
        "kind": "versioned",
        "description": "Stale trap with arithmetic: the fee dropped from 15% to 10%, so the answer must use 10%.",
        "question": "I'm returning opened headphones that cost $200. How much will I get back?",
        "relevant": ["Refunds > Restocking fee"],
        "reference_answer": "$180. Opened electronics are refunded minus a 10% restocking fee, which is $20 on a "
        "$200 item.",
        "answer_facts": [["$180", "180"]],
        "forbidden_facts": ["$170"],
    },
    {
        "id": "versioned-return-shipping-free",
        "kind": "versioned",
        "description": "Stale trap: the old 'Return label' section said return shipping was always free.",
        "question": "Is return shipping always free?",
        "relevant": ["Returns > Label"],
        "reference_answer": "No. It is free only when the store caused the return; otherwise $6.95 is deducted "
        "from the refund.",
        "answer_facts": ["$6.95"],
    },
    {
        "id": "multi-refund-timeline-and-method",
        "kind": "multi_section",
        "description": "Positive, two documents: the refund timing is in Returns, the destination is in Refunds.",
        "question": "After I send an item back, how long until I'm refunded, and where does the money go?",
        "relevant": ["Returns > Timeline", "Refunds > Payment method"],
        "reference_answer": "The refund is issued 5 business days after the warehouse scans the return and goes to "
        "the original payment method. Card refunds then take 5 to 10 business days to show on a statement.",
        "answer_facts": [["5 business days", "five business days"], "original payment method"],
    },
    {
        "id": "multi-return-changed-mind-costs",
        "kind": "multi_section",
        "description": "Positive, three sections in two documents: condition, the original shipping fee, and the "
        "return label cost for a customer-caused return.",
        "question": "If I return a sweater because I changed my mind, what condition must it be in, and what "
        "shipping costs do I lose?",
        "relevant": ["Returns > Condition", "Refunds > Shipping fees", "Returns > Label"],
        "reference_answer": "It must be unworn, unwashed, with the original tags. The original shipping fee is not "
        "refunded, and $6.95 for return shipping is deducted from the refund, because the store did not cause "
        "the return.",
        "answer_facts": ["$6.95"],
    },
    {
        "id": "multi-watch-refund-timeline",
        "kind": "multi_section",
        "description": "Positive, two documents: the standard timeline plus the high-value inspection.",
        "question": "I'm returning an $899 watch. How long after the warehouse receives it until I'm refunded?",
        "relevant": ["Returns > Timeline", "Refunds > Window > High-value items"],
        "reference_answer": "Up to 8 business days: the refund is issued 5 business days after the scan, and items "
        "over $500 add up to 3 business days for inspection.",
        "answer_facts": [["5 business days", "five business days"], ["3 business days", "three business days"]],
    },
    {
        "id": "multi-damaged-late-report",
        "kind": "multi_section",
        "description": "Positive, two documents: the 48 hour damage report window has passed, but the 30 day "
        "refund window has not.",
        "question": "My mug arrived cracked five days ago and I haven't reported it yet. What are my options?",
        "relevant": ["Damaged and wrong items > Reporting", "Refunds > Window"],
        "reference_answer": "Damage must be reported within 48 hours of delivery, so it is too late for the "
        "damaged-item process. A regular refund can still be requested within 30 days of delivery.",
        "answer_facts": [["48 hours", "two days", "2 days"], ["30 days", "30-day"]],
    },
    {
        "id": "multi-damaged-fees",
        "kind": "multi_section",
        "description": "Positive, two sections: store-caused returns refund shipping and waive the restocking fee.",
        "question": "If a laptop arrives damaged and I return it, do I get the shipping back, and is there a "
        "restocking fee?",
        "relevant": ["Refunds > Shipping fees", "Refunds > Restocking fee"],
        "reference_answer": "Yes, both the original and the return shipping are refunded because the store caused "
        "the return, and the restocking fee is waived for items that arrive damaged.",
    },
    {
        "id": "multi-shipping-express-and-free",
        "kind": "multi_section",
        "description": "Positive, two sections: free shipping covers standard only, and express has its own price.",
        "question": "My order is over $50. Do I get free express shipping?",
        "relevant": ["Shipping > Free shipping", "Shipping > Express"],
        "reference_answer": "No. Orders over $50 ship free with standard shipping only. Express is never free and "
        "costs $14.99.",
        "answer_facts": ["$14.99"],
    },
    {
        "id": "multi-warranty-accident-and-claim",
        "kind": "multi_section",
        "description": "Positive, two sections: accidental damage is excluded, and what a claim would need.",
        "question": "I dropped my speaker and the case cracked. Can I file a warranty claim, and what would I "
        "need?",
        "relevant": ["Warranty > Exclusions", "Warranty > Claims"],
        "reference_answer": "Accidental damage is not covered by the warranty. A claim for a real defect needs the "
        "order id, a short description, and a photo or video.",
    },
    {
        "id": "multi-account-closure-and-invoices",
        "kind": "multi_section",
        "description": "Positive, two documents: order history retention in Account and invoice retention in "
        "Privacy.",
        "question": "If I close my account, how long do you keep my order history and my invoices?",
        "relevant": ["Account > Closure", "Privacy > Invoices"],
        "reference_answer": "Order history is kept for 7 years after closing, and invoices are retained for 7 "
        "years.",
        "answer_facts": [["7 years", "seven years"]],
    },
    {
        "id": "multi-privacy-deletion-and-invoices",
        "kind": "multi_section",
        "description": "Positive, two sections: deletion does not remove invoices.",
        "question": "If I ask you to delete my account, will my invoices be deleted too?",
        "relevant": ["Privacy > Deletion", "Privacy > Invoices"],
        "reference_answer": "No. Deletion is completed within 30 days, but invoices are kept for 7 years because "
        "tax law requires them.",
        "answer_facts": [["7 years", "seven years"]],
    },
    {
        "id": "multi-payments-options",
        "kind": "multi_section",
        "description": "Positive, three sections: cards, wallets, and cash.",
        "question": "What can I pay with? Cards, PayPal, or cash when it's delivered?",
        "relevant": ["Payments > Cards", "Payments > Digital wallets", "Payments > Cash"],
        "reference_answer": "Visa, Mastercard, and American Express cards, plus Apple Pay and Google Pay. PayPal "
        "and cash on delivery are not accepted.",
    },
    {
        "id": "multi-guest-return",
        "kind": "multi_section",
        "description": "Positive, two documents: guest orders start returns from the email link.",
        "question": "I checked out as a guest. How do I return something?",
        "relevant": ["Returns > Label", "Account > Guest checkout"],
        "reference_answer": "Use the return link in the shipping confirmation email. Guest orders are not linked "
        "to an account, and can be looked up with the order id and the checkout email.",
    },
    {
        "id": "unanswerable-gift-card-purchase",
        "kind": "unanswerable",
        "description": "Negative, near miss: gift cards appear in Final sale and Discount codes, but buying one is "
        "never described.",
        "question": "Can I buy a gift card for a friend?",
        "relevant": [],
        "answerable": False,
        "reference_answer": "The policies do not say whether gift cards can be bought. The answer should say it "
        "doesn't know.",
    },
    {
        "id": "unanswerable-phone-number",
        "kind": "unanswerable",
        "description": "Negative, near miss: the corpus has a privacy email address but no phone number.",
        "question": "What is your customer service phone number?",
        "relevant": [],
        "answerable": False,
        "reference_answer": "The policies do not list a phone number. The answer should say it doesn't know.",
    },
    {
        "id": "unanswerable-student-discount",
        "kind": "unanswerable",
        "description": "Negative, near miss: discount codes are covered, but no student discount is mentioned.",
        "question": "Do you offer a student discount?",
        "relevant": [],
        "answerable": False,
        "reference_answer": "The policies do not mention a student discount. The answer should say it doesn't "
        "know.",
    },
    {
        "id": "unanswerable-overnight-delivery",
        "kind": "unanswerable",
        "description": "Negative, near miss: same-day shipping cutoffs exist, but overnight delivery is not "
        "offered or described.",
        "question": "Can I get overnight delivery?",
        "relevant": [],
        "answerable": False,
        "reference_answer": "The policies describe standard and express shipping only and do not mention "
        "overnight delivery. The answer should say it doesn't know.",
    },
    {
        "id": "unanswerable-in-store-pickup",
        "kind": "unanswerable",
        "description": "Negative: in-store pickup is not in the corpus.",
        "question": "Can I pick up my order at one of your stores?",
        "relevant": [],
        "answerable": False,
        "reference_answer": "The policies do not mention store pickup. The answer should say it doesn't know.",
    },
    {
        "id": "unanswerable-loyalty-points",
        "kind": "unanswerable",
        "description": "Negative: there is no loyalty program in the corpus.",
        "question": "How many loyalty points do I earn per dollar spent?",
        "relevant": [],
        "answerable": False,
        "reference_answer": "The policies do not describe a loyalty program. The answer should say it doesn't "
        "know.",
    },
    {
        "id": "unanswerable-gift-wrapping",
        "kind": "unanswerable",
        "description": "Negative: gift wrapping is not in the corpus.",
        "question": "Do you offer gift wrapping?",
        "relevant": [],
        "answerable": False,
        "reference_answer": "The policies do not mention gift wrapping. The answer should say it doesn't know.",
    },
    {
        "id": "unanswerable-store-hours",
        "kind": "unanswerable",
        "description": "Negative: physical store hours are not in the corpus.",
        "question": "What time does your store open on Sundays?",
        "relevant": [],
        "answerable": False,
        "reference_answer": "The policies do not include store hours. The answer should say it doesn't know.",
    },
    {
        "id": "unanswerable-off-domain",
        "kind": "unanswerable",
        "description": "Negative, off domain: a general-knowledge question must be declined, not answered from "
        "world knowledge.",
        "question": "What is the capital of Australia?",
        "relevant": [],
        "answerable": False,
        "reference_answer": "This is not a store policy question. The answer should say it doesn't know from the "
        "provided context.",
    },
]
