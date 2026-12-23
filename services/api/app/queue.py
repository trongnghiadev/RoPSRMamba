"""Hàng đợi suy luận. Không có QUEUE_URL thì API từ chối yêu cầu mới, các route đọc vẫn chạy."""
import json


class SqsQueue:
    def __init__(self, url):
        import boto3
        self.sqs, self.url = boto3.client("sqs"), url

    def send(self, messages):
        """Gửi hết hoặc ném lỗi. Lỗi giữa chừng có thể đã gửi một phần; bên nhận chịu được."""
        for i in range(0, len(messages), 10):
            part = messages[i:i + 10]
            r = self.sqs.send_message_batch(QueueUrl=self.url, Entries=[{"Id": str(k), "MessageBody": json.dumps(m)} for k, m in enumerate(part)])
            if r.get("Failed"):
                raise RuntimeError(f"SQS từ chối {len(r['Failed'])} tin")
