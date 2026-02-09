from typing import Optional

from backend.agent.intents import (
    CHECK_STATUS,
    CANCEL_ORDER,
    DELIVERY_ETA,
    REFUND_POLICY,
    REFUND_REQUEST,
    HUMAN_SUPPORT,
    GREETING,
)
from backend.agent.language import choose_text
from backend.database.db import cancel_order, create_ticket, get_order, get_refund_policy


def build_order_id_prompt(intent: str, language_style: str) -> str:
    if intent == CANCEL_ORDER:
        return choose_text(
            language_style,
            "Please enter your order ID so I can cancel your order.",
            "Please apna order ID enter karo, main aapka order cancel kar deta hoon.",
        )
    if intent == DELIVERY_ETA:
        return choose_text(
            language_style,
            "Please enter your order ID to check the expected delivery timeline.",
            "Expected delivery check karne ke liye please apna order ID enter karo.",
        )
    if intent == REFUND_REQUEST:
        return choose_text(
            language_style,
            "Please enter your order ID to create a refund request.",
            "Refund request banane ke liye please apna order ID enter karo.",
        )
    return choose_text(
        language_style,
        "Please enter your order ID.",
        "Please apna order ID enter karo.",
    )


def handle_user_request(intent: str, order_id: Optional[str], language_style: str) -> str:
    if intent == GREETING:
        return choose_text(
            language_style,
            "Hello! How can I help you today?",
            "Hello! Main aaj aapki kaise help kar sakta hoon?",
        )

    if intent == CHECK_STATUS:
        if not order_id:
            return build_order_id_prompt(intent, language_style)
        order = get_order(order_id)
        if not order:
            return choose_text(
                language_style,
                f"I couldn't find an order with ID {order_id}.",
                f"Mujhe order ID {order_id} ka order nahi mila.",
            )
        status = (order.get("status") or "").lower()
        payment_status = (order.get("payment_status") or "").lower()
        if status == "cancelled":
            if payment_status == "refund_initiated":
                return choose_text(
                    language_style,
                    (
                        f"Order {order_id} for {order['user_name']} is cancelled. "
                        "Refund has been initiated and will be processed in 3-5 business days."
                    ),
                    (
                        f"Order {order_id} ({order['user_name']}) cancel ho chuka hai. "
                        "Refund initiate ho gaya hai aur 3-5 business days me process ho jayega."
                    ),
                )
            if payment_status == "paid":
                return choose_text(
                    language_style,
                    (
                        f"Order {order_id} for {order['user_name']} is cancelled. "
                        "Payment was received and refund will be processed in 3-5 business days."
                    ),
                    (
                        f"Order {order_id} ({order['user_name']}) cancel ho chuka hai. "
                        "Payment receive ho chuki hai aur refund 3-5 business days me process ho jayega."
                    ),
                )
            return choose_text(
                language_style,
                f"Order {order_id} for {order['user_name']} is cancelled.",
                f"Order {order_id} ({order['user_name']}) cancel ho chuka hai.",
            )
        return choose_text(
            language_style,
            (
                f"Order {order_id} for {order['user_name']} is currently {order['status']}. "
                f"Payment status is {order['payment_status']}."
            ),
            (
                f"Order {order_id} ({order['user_name']}) ka current status {order['status']} hai. "
                f"Payment status {order['payment_status']} hai."
            ),
        )

    if intent == CANCEL_ORDER:
        if not order_id:
            return build_order_id_prompt(intent, language_style)
        order = get_order(order_id)
        if not order:
            return choose_text(
                language_style,
                f"I couldn't find an order with ID {order_id}.",
                f"Mujhe order ID {order_id} ka order nahi mila.",
            )
        if order["can_cancel"] == "yes":
            cancel_order(order_id)
            if (order.get("payment_status") or "").lower() == "paid" and (order.get("can_refund") or "").lower() == "yes":
                return choose_text(
                    language_style,
                    (
                        f"Order {order_id} has been cancelled successfully. "
                        "Refund has been initiated and will be processed in 3-5 business days."
                    ),
                    (
                        f"Order {order_id} successfully cancel kar diya gaya hai. "
                        "Refund initiate ho gaya hai aur 3-5 business days me process ho jayega."
                    ),
                )
            return choose_text(
                language_style,
                f"Order {order_id} has been cancelled successfully.",
                f"Order {order_id} successfully cancel kar diya gaya hai.",
            )
        return choose_text(
            language_style,
            f"Order {order_id} is not eligible for cancellation.",
            f"Order {order_id} cancellation ke liye eligible nahi hai.",
        )

    if intent == DELIVERY_ETA:
        if not order_id:
            return build_order_id_prompt(intent, language_style)
        order = get_order(order_id)
        if not order:
            return choose_text(
                language_style,
                f"I couldn't find an order with ID {order_id}.",
                f"Mujhe order ID {order_id} ka order nahi mila.",
            )
        status = (order.get("status") or "").lower()
        eta = order.get("expected_delivery") or "not available"
        if status == "delivered":
            return choose_text(
                language_style,
                f"Order {order_id} is already delivered on {eta}.",
                f"Order {order_id} already {eta} ko deliver ho chuka hai.",
            )
        if status == "cancelled":
            return choose_text(
                language_style,
                f"Order {order_id} is cancelled, so delivery is not applicable.",
                f"Order {order_id} cancel ho chuka hai, isliye delivery applicable nahi hai.",
            )
        return choose_text(
            language_style,
            f"Order {order_id} is expected to be delivered by {eta}.",
            f"Order {order_id} ka expected delivery time {eta} tak hai.",
        )

    if intent == REFUND_POLICY:
        policy = get_refund_policy()
        if not policy:
            return choose_text(
                language_style,
                "Refund policy is currently unavailable.",
                "Refund policy abhi available nahi hai.",
            )
        return policy

    if intent == REFUND_REQUEST:
        if not order_id:
            return build_order_id_prompt(intent, language_style)
        order = get_order(order_id)
        if not order:
            return choose_text(
                language_style,
                f"I couldn't find an order with ID {order_id}.",
                f"Mujhe order ID {order_id} ka order nahi mila.",
            )
        if order["can_refund"] == "yes":
            ticket_id = create_ticket(order_id, "Refund request")
            return choose_text(
                language_style,
                f"Your refund request has been created for order {order_id}. Ticket ID: {ticket_id}.",
                f"Order {order_id} ke liye refund request create ho gayi hai. Ticket ID: {ticket_id}.",
            )
        return choose_text(
            language_style,
            f"Order {order_id} is not eligible for refund.",
            f"Order {order_id} refund ke liye eligible nahi hai.",
        )

    if intent == HUMAN_SUPPORT:
        ticket_id = create_ticket(order_id, "User requested human support")
        return choose_text(
            language_style,
            (
                "You are being connected to customer support. Please wait. "
                f"Support ticket ID: {ticket_id}."
            ),
            (
                "Aapko customer support se connect kiya ja raha hai, please wait. "
                f"Support ticket ID: {ticket_id}."
            ),
        )

    return choose_text(
        language_style,
        "I'm not sure how to help with that. Please ask about order status, cancellation, delivery, or refunds.",
        "Main isme help nahi kar pa raha. Aap order status, cancellation, delivery ya refund ke baare me puch sakte ho.",
    )
