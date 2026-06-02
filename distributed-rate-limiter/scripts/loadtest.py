"""
Load test with Locust.

Run:
    locust -f scripts/loadtest.py --host http://localhost:8000

Then open http://localhost:8089 to configure and start the test.
"""
import random
from locust import HttpUser, task, between


class RateLimiterUser(HttpUser):
    """Simulates clients hitting the rate limit check endpoint."""
    wait_time = between(0.01, 0.1)

    def on_start(self):
        # Each simulated user gets a random key pool
        self.user_ids = [f"user:{random.randint(1, 1000)}" for _ in range(5)]

    @task(5)
    def check_sliding_window_counter(self):
        self.client.post("/api/v1/check", json={
            "key": random.choice(self.user_ids),
            "limit": 100,
            "period": 60,
            "algorithm": "sliding_window_counter",
        }, name="/api/v1/check [sliding_window_counter]")

    @task(2)
    def check_token_bucket(self):
        self.client.post("/api/v1/check", json={
            "key": random.choice(self.user_ids),
            "limit": 100,
            "period": 60,
            "burst": 20,
            "algorithm": "token_bucket",
        }, name="/api/v1/check [token_bucket]")

    @task(1)
    def check_fixed_window(self):
        self.client.post("/api/v1/check", json={
            "key": random.choice(self.user_ids),
            "limit": 100,
            "period": 60,
            "algorithm": "fixed_window",
        }, name="/api/v1/check [fixed_window]")

    @task(1)
    def bulk_check(self):
        self.client.post("/api/v1/check/bulk", json={
            "requests": [
                {"key": uid, "limit": 100, "period": 60}
                for uid in random.sample(self.user_ids, 3)
            ]
        }, name="/api/v1/check/bulk")

    @task(1)
    def health(self):
        self.client.get("/health", name="/health")
