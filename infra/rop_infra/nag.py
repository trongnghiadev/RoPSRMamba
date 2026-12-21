"""Ghi nhận ngoại lệ cdk-nag kèm lý do (cdk-nag 3: Validations.acknowledge)."""
from aws_cdk import Acknowledgment, Validations


def ack(construct, rule, reason):
    Validations.of(construct).acknowledge(Acknowledgment(id=rule, reason=reason))
