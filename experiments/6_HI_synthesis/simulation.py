"""Discrete-event HI and LoRa simulation."""

from __future__ import annotations

import heapq
import math
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from decisions import DecisionPolicy, DecisionState
from hi_constants import (ACK_BYTES, CAPACITY_S, DEFAULT_ERROR_RATE, DEFAULT_INTERVAL_S,
                          DEFAULT_MAX_RETRIES, DEFAULT_SEED, DEFAULT_SPREADING_FACTOR,
                          HEADER_BYTES, MAX_RESULT_LABEL_BYTES, PERIOD_S, REFILL_S,
                          RESULT_PAYLOAD_OVERHEAD_BYTES)
from timing import Timings, airtime_s, image_packets


def confidence_from_logits(scores: dict[str, float]) -> float:
    if not scores:
        raise ValueError("An edge prediction has no scores")
    values = list(scores.values())
    if not all(math.isfinite(value) for value in values):
        raise ValueError("An edge prediction has non-finite scores")
    maximum = max(values)
    return 1.0 / sum(math.exp(value - maximum) for value in values)


@dataclass
class Budget:
    balance: float = CAPACITY_S
    last_period: int = 0

    def update(self, time_s: float) -> None:
        period = int(time_s // PERIOD_S)
        if period > self.last_period:
            self.balance = min(CAPACITY_S, self.balance + (period - self.last_period) * REFILL_S)
            self.last_period = period

    def next_time(self, time_s: float, needed: float) -> float:
        if needed > CAPACITY_S:
            raise ValueError("Packet airtime exceeds the maximum budget")
        periods = max(1, math.ceil((needed - self.balance) / REFILL_S))
        return (int(time_s // PERIOD_S) + periods) * PERIOD_S


@dataclass
class Job:
    index: int
    kind: str
    packets: list[int]
    ready_s: float
    reserved_s: float
    packet_index: int = 0
    attempt: int = 0


@dataclass
class Simulation:
    edge_records: list[dict[str, Any]]
    cloud_records: dict[str, dict[str, Any]]
    quality: str
    policy: DecisionPolicy
    timings: Timings
    seed: int = DEFAULT_SEED
    interval_s: float = DEFAULT_INTERVAL_S
    error_rate: float = DEFAULT_ERROR_RATE
    max_retries: int = DEFAULT_MAX_RETRIES
    spreading_factor: int = DEFAULT_SPREADING_FACTOR
    edge_budget: Budget = field(default_factory=Budget, init=False)
    receiver_budget: Budget = field(default_factory=Budget, init=False)

    def run(self) -> tuple[list[dict[str, Any]], dict[str, Any], list[tuple[float, float]]]:
        if (not math.isfinite(self.interval_s) or self.interval_s <= 0
                or not 0 <= self.error_rate <= 1 or self.max_retries < 0):
            raise ValueError("Invalid classification interval, error rate, or retry limit")
        random_loss = random.Random(self.seed)
        events: list[tuple[float, int, str, Any]] = []
        sequence = 0
        queue: deque[Job] = deque()
        current: Job | None = None
        reserved = 0.0
        edge_airtime = 0.0
        receiver_airtime = 0.0
        retries = 0
        peak_pending = 0
        trace = [(0.0, self.edge_budget.balance)]
        last_trace_bucket = 0
        output: list[dict[str, Any]] = []

        def schedule(time_s: float, kind: str, payload: Any = None) -> None:
            nonlocal sequence
            sequence += 1
            heapq.heappush(events, (time_s, sequence, kind, payload))

        def trace_budget(time_s: float, force: bool = False) -> None:
            nonlocal last_trace_bucket
            bucket = int(time_s // self.interval_s)
            if force or bucket > last_trace_bucket:
                trace.append((time_s, self.edge_budget.balance))
                last_trace_bucket = bucket

        def make_result(index: int, now: float) -> Job:
            label = str(output[index]["edge"]["prediction"])
            label_bytes = len(label.encode("utf-8"))
            if not 1 <= label_bytes <= MAX_RESULT_LABEL_BYTES:
                raise ValueError(f"Result label has invalid encoded length: {label!r}")
            packet = HEADER_BYTES + RESULT_PAYLOAD_OVERHEAD_BYTES + label_bytes
            return Job(index, "result", [packet], now,
                       airtime_s(packet, self.spreading_factor))

        def enqueue(job: Job) -> None:
            nonlocal reserved, peak_pending
            reserved += job.reserved_s
            queue.append(job)
            peak_pending = max(peak_pending, len(queue) + int(current is not None))

        def pump(now: float) -> None:
            nonlocal current
            if current is None and queue:
                current = queue.popleft()
                schedule(max(now, current.ready_s), "send")

        processing_s = (self.timings.capture_s + self.timings.resize_s +
                        self.timings.preprocess_s + self.timings.inference_s)
        for index in range(len(self.edge_records)):
            schedule(index * self.interval_s + processing_s, "decision", index)
            output.append({})

        while events:
            now, _, kind, payload = heapq.heappop(events)
            for period in range(self.edge_budget.last_period + 1, int(now // PERIOD_S) + 1):
                boundary = period * PERIOD_S
                trace.append((boundary, self.edge_budget.balance))
                self.edge_budget.update(boundary)
                trace.append((boundary, self.edge_budget.balance))
            self.receiver_budget.update(now)
            trace_budget(now)

            if kind == "decision":
                index = payload
                edge = self.edge_records[index]
                image = edge["image"]
                if image not in self.cloud_records:
                    raise ValueError(f"Missing cloud prediction for {image}")
                cloud = self.cloud_records[image]
                confidence = confidence_from_logits(edge["scores"])
                state = DecisionState(now, self.edge_budget.balance,
                                      self.edge_budget.balance - reserved,
                                      self.receiver_budget.balance,
                                      len(queue) + int(current is not None), self.quality)
                decision = self.policy.decide(edge, confidence, state)
                if not isinstance(decision, bool):
                    raise TypeError("Decision plugin must return a bool")
                output[index] = {
                    "edge": edge, "edge_confidence": confidence,
                    "HI_decision": decision, "offload_attempted": False, "offloaded": False,
                    "error_message": None, "result_delivered": False,
                    "classification_start_s": index * self.interval_s,
                    "decision_time_s": now, "result_time_s": None,
                    "edge_budget_at_decision_s": self.edge_budget.balance,
                    "available_budget_at_decision_s": self.edge_budget.balance - reserved,
                }
                if decision:
                    packets = image_packets(int(cloud["size_bytes"]))
                    needed = sum(airtime_s(size, self.spreading_factor) for size in packets)
                    if self.edge_budget.balance - reserved >= needed:
                        output[index]["offload_attempted"] = True
                        enqueue(Job(index, "image", packets, now + self.timings.encode(self.quality), needed))
                    else:
                        output[index]["error_message"] = "Insufficient LoRa budget for image"
                        enqueue(make_result(index, now))
                else:
                    enqueue(make_result(index, now))
                pump(now)

            elif kind == "send":
                if current is None:
                    raise RuntimeError("Scheduled transmission has no active job")
                packet_airtime = airtime_s(current.packets[current.packet_index], self.spreading_factor)
                if current.kind == "result" and current.attempt == 0 and self.edge_budget.balance < packet_airtime:
                    schedule(self.edge_budget.next_time(now, packet_airtime), "send")
                    continue
                if current.attempt == 0:
                    if current.packet_index == 0:
                        key = "image_transfer_start_s" if current.kind == "image" else "edge_result_transfer_start_s"
                        output[current.index][key] = now
                    current.reserved_s -= packet_airtime
                    reserved -= packet_airtime
                self.edge_budget.balance -= packet_airtime
                edge_airtime += packet_airtime
                trace_budget(now)
                schedule(now + packet_airtime, "data_done")

            elif kind == "data_done":
                if current is None:
                    raise RuntimeError("Data completion has no active job")
                if random_loss.random() < self.error_rate:
                    schedule(now + self.timings.ack_timeout_s, "timeout")
                else:
                    ack_airtime = airtime_s(ACK_BYTES, self.spreading_factor)
                    self.receiver_budget.balance -= ack_airtime
                    receiver_airtime += ack_airtime
                    if random_loss.random() < self.error_rate:
                        schedule(now + max(ack_airtime, self.timings.ack_timeout_s), "timeout")
                    else:
                        overhead = (self.timings.result_ack_wait_s if current.kind == "result"
                                    else self.timings.fragment_overhead_s)
                        schedule(now + max(ack_airtime, overhead), "packet_done")

            elif kind == "timeout":
                if current is None:
                    raise RuntimeError("Timeout has no active job")
                if current.attempt < self.max_retries:
                    current.attempt += 1
                    retries += 1
                    schedule(now, "send")
                else:
                    job = current
                    reserved -= job.reserved_s
                    current = None
                    if job.kind == "image":
                        output[job.index]["error_message"] = "LoRa transmission failed due to packet loss"
                        enqueue(make_result(job.index, now))
                    else:
                        previous = output[job.index]["error_message"]
                        failure = "Edge result transmission failed due to packet loss"
                        if previous:
                            output[job.index]["error_message"] = previous + "; " + failure
                        else:
                            output[job.index]["error_message"] = failure
                        output[job.index]["result_time_s"] = now
                    pump(now)

            elif kind == "packet_done":
                if current is None:
                    raise RuntimeError("Packet completion has no active job")
                current.packet_index += 1
                current.attempt = 0
                if current.packet_index < len(current.packets):
                    schedule(now, "send")
                else:
                    job = current
                    reserved -= job.reserved_s
                    current = None
                    if job.kind == "image":
                        output[job.index]["offloaded"] = True
                        output[job.index]["image_transfer_end_s"] = now
                        output[job.index]["cloud"] = self.cloud_records[self.edge_records[job.index]["image"]]
                        schedule(now + self.timings.cloud(self.quality), "cloud_done", job.index)
                    else:
                        output[job.index]["result_delivered"] = True
                        output[job.index]["result_time_s"] = now
                        output[job.index]["prediction"] = output[job.index]["edge"]["prediction"]
                    trace_budget(now, True)
                    pump(now)

            elif kind == "cloud_done":
                output[payload]["result_delivered"] = True
                output[payload]["result_time_s"] = now
                output[payload]["prediction"] = output[payload]["cloud"]["prediction"]
            else:
                raise RuntimeError(f"Unknown event: {kind}")

        trace_budget(now if output else 0.0, True)
        delivered = sum(bool(row["result_delivered"]) for row in output)
        correct = sum(row.get("prediction") == row["edge"]["true_label"]
                      for row in output if row["result_delivered"])
        offloaded = sum(bool(row["offloaded"]) for row in output)
        selected = sum(bool(row["HI_decision"]) for row in output)
        admitted = sum(bool(row["offload_attempted"]) for row in output)
        latencies = [row["result_time_s"] - row["classification_start_s"]
                     for row in output if row["result_delivered"]]
        delivered_edge = [row for row in output if row["result_delivered"] and not row["offloaded"]]
        delivered_cloud = [row for row in output if row["result_delivered"] and row["offloaded"]]
        summary = {
            "quality": self.quality, "classifications": len(output),
            "HI_decisions": selected, "offload_attempted": admitted, "offloaded": offloaded,
            "missed_offloads": selected - offloaded,
            "budget_fallbacks": selected - admitted, "failed_image_transfers": admitted - offloaded,
            "offload_rate": offloaded / len(output) if output else 0.0,
            "delivered": delivered, "undelivered": len(output) - delivered,
            "correct": correct,
            "accuracy_delivered": correct / delivered if delivered else None,
            "accuracy_all": correct / len(output) if output else None,
            "accuracy_edge_delivered": (sum(row["prediction"] == row["edge"]["true_label"]
                                            for row in delivered_edge) / len(delivered_edge)
                                         if delivered_edge else None),
            "accuracy_cloud_delivered": (sum(row["prediction"] == row["edge"]["true_label"]
                                             for row in delivered_cloud) / len(delivered_cloud)
                                          if delivered_cloud else None),
            "mean_delivered_latency_s": sum(latencies) / len(latencies) if latencies else None,
            "max_delivered_latency_s": max(latencies) if latencies else None,
            "peak_pending_transmissions": peak_pending,
            "duration_s": max((row["result_time_s"] for row in output), default=0.0),
            "edge_airtime_s": edge_airtime, "receiver_airtime_s": receiver_airtime,
            "edge_budget_final_s": self.edge_budget.balance,
            "receiver_budget_final_s": self.receiver_budget.balance,
            "retries": retries,
        }
        return output, summary, trace
