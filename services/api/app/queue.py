"""Hàng đợi suy luận. Không có QUEUE_URL thì API từ chối yêu cầu mới, các route đọc vẫn chạy."""
import json
import logging

COUNTS = ("ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible")


class SqsQueue:
    def __init__(self, url):
        import boto3
        self.sqs, self.url = boto3.client("sqs"), url

    def stats(self):
        """Số tin theo SQS, chỉ gần đúng."""
        a = self.sqs.get_queue_attributes(QueueUrl=self.url, AttributeNames=[*COUNTS, "RedrivePolicy"])["Attributes"]
        return {"kind": "sqs", "waiting": int(a[COUNTS[0]]), "running": int(a[COUNTS[1]]), "dead": self.dead(a.get("RedrivePolicy"))}

    def dead(self, redrive):
        """Số tin hỏng, nằm ở hàng đợi khác (DLQ, cùng tài khoản và vùng). Không đọc được thì None: chưa biết khác với không có tin hỏng."""
        if not redrive:
            return None
        try:
            name = json.loads(redrive)["deadLetterTargetArn"].rsplit(":", 1)[1]
            a = self.sqs.get_queue_attributes(QueueUrl=f"{self.url.rsplit('/', 1)[0]}/{name}", AttributeNames=[*COUNTS])["Attributes"]
            return sum(int(a[k]) for k in COUNTS)
        except Exception as e:
            logging.warning("không đọc được DLQ: %s", type(e).__name__)
            return None

    def send(self, messages):
        """Gửi hết hoặc ném lỗi. Lỗi giữa chừng có thể đã gửi một phần; bên nhận chịu được."""
        for i in range(0, len(messages), 10):
            part = messages[i:i + 10]
            r = self.sqs.send_message_batch(QueueUrl=self.url, Entries=[{"Id": str(k), "MessageBody": json.dumps(m)} for k, m in enumerate(part)])
            if r.get("Failed"):
                raise RuntimeError(f"SQS từ chối {len(r['Failed'])} tin")
