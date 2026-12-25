"""Discrete-event HI and LoRa simulation."""

from __future__ import annotations

import heapq
import math
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from .decisions import (DecisionPolicy, DecisionState, QualityCandidate,
                        confidence_from_probabilities, resolve_decision)
from .hi_constants import (ACK_BYTES, BANDWIDTH_HZ, CAPACITY_S, CODING_RATE,
                          DEFAULT_DUTY_CYCLE_PERCENT, DEFAULT_DUTY_WINDOW_S,
                          DEFAULT_ERROR_RATE, DEFAULT_IMAGE_QUEUE_BYTES,
                          DEFAULT_INTERVAL_S, DEFAULT_RESULT_QUEUE_BYTES,
                          DEFAULT_MAX_RETRIES, DEFAULT_SEED, DEFAULT_SPREADING_FACTOR,
                          HEADER_BYTES, PERIOD_S, PREAMBLE_SYMBOLS, REFILL_S, RESULT_BATCH_COUNT_BYTES,
                          RESULT_RECORD_BYTES, RESULTS_PER_PACKET)
from .radio import RadioSettings
from .timing import Timings, image_packets


@dataclass
class Budget:
    balance: float = CAPACITY_S
    last_period: int = 0
    capacity_s: float = CAPACITY_S
    refill_s: float = REFILL_S

    def update(self, time_s: float) -> None:
        period = int(time_s // PERIOD_S)
        if period > self.last_period:
            self.balance = min(self.capacity_s, self.balance + (period - self.last_period) * self.refill_s)
            self.last_period = period

    def next_time(self, time_s: float, needed: float) -> float:
        if needed > self.capacity_s:
            raise ValueError("Packet airtime exceeds the maximum budget")
        periods = max(1, math.ceil((needed - self.balance) / self.refill_s))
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
    image_bytes: int = 0
    result_indices: list[int] = field(default_factory=list)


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
    image_queue_bytes: int = DEFAULT_IMAGE_QUEUE_BYTES
    result_queue_bytes: int = DEFAULT_RESULT_QUEUE_BYTES
    bandwidth_hz: int = BANDWIDTH_HZ
    coding_rate: int = CODING_RATE
    preamble_symbols: int = PREAMBLE_SYMBOLS
    duty_cycle_percent: float = DEFAULT_DUTY_CYCLE_PERCENT
    duty_window_s: float = DEFAULT_DUTY_WINDOW_S
    initial_budget_s: float | None = None
    cloud_variants: dict[str, dict[str, dict[str, Any]]] | None = None
    radio: RadioSettings = field(init=False, repr=False)
    edge_budget: Budget = field(init=False)
    receiver_budget: Budget = field(init=False)

    def __post_init__(self) -> None:
        self.radio = RadioSettings(
            spreading_factor=self.spreading_factor, bandwidth_hz=self.bandwidth_hz,
            coding_rate=self.coding_rate, preamble_symbols=self.preamble_symbols,
            duty_cycle_percent=self.duty_cycle_percent, duty_window_s=self.duty_window_s,
            initial_budget_s=self.initial_budget_s)
        self.edge_budget = Budget(balance=self.radio.initial_balance_s,
                                  capacity_s=self.radio.budget_capacity_s,
                                  refill_s=self.radio.budget_refill_s)
        self.receiver_budget = Budget(balance=self.radio.initial_balance_s,
                                      capacity_s=self.radio.budget_capacity_s,
                                      refill_s=self.radio.budget_refill_s)

    def run(self) -> tuple[list[dict[str, Any]], dict[str, Any], list[tuple[float, float]]]:
        if (not math.isfinite(self.interval_s) or self.interval_s <= 0
                or not 0 <= self.error_rate <= 1 or self.max_retries < 0):
            raise ValueError("Invalid classification interval, error rate, or retry limit")
        batch_header = HEADER_BYTES + RESULT_BATCH_COUNT_BYTES
        if self.image_queue_bytes < 0 or self.result_queue_bytes < batch_header + RESULT_RECORD_BYTES:
            raise ValueError("Image capacity must be nonnegative and result capacity must fit one result")
        random_loss = random.Random(self.seed)
        events: list[tuple[float, int, str, Any]] = []
        sequence = 0
        queue: deque[Job] = deque()
        results_queue: deque[int] = deque()
        current: Job | None = None
        reserved = 0.0
        image_memory = 0
        result_records = 0
        peak_image_memory = 0
        peak_result_memory = 0
        decisions_completed = 0
        result_packets = 0
        dropped_results = 0
        memory_fallbacks = 0
        budget_fallbacks = 0
        edge_airtime = 0.0
        receiver_airtime = 0.0
        retries = 0
        peak_pending = 0
        trace = [(0.0, self.edge_budget.balance)]
        last_trace_bucket = 0
        last_event_time = 0.0
        output: list[dict[str, Any]] = []
        variants = (self.cloud_variants if self.cloud_variants is not None
                    else {self.quality: self.cloud_records})
        candidate_cache: dict[tuple[str, str], tuple[list[int], QualityCandidate]] = {}

        def image_options(image: str) -> dict[str, tuple[list[int], QualityCandidate]]:
            options = {}
            for quality, clouds in variants.items():
                key = (quality, image)
                if key not in candidate_cache:
                    if image not in clouds:
                        raise ValueError(f"Missing cloud prediction for {image} at quality {quality}")
                    size = int(clouds[image]["size_bytes"])
                    packets = image_packets(size)
                    candidate_cache[key] = (packets, QualityCandidate(
                        quality, size, sum(self.radio.airtime_s(packet_size)
                                           for packet_size in packets)))
                options[quality] = candidate_cache[key]
            return options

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

        def result_memory() -> int:
            return result_records * RESULT_RECORD_BYTES + (batch_header if result_records else 0)

        def available_budget() -> float:
            full, remaining = divmod(len(results_queue), RESULTS_PER_PACKET)
            pending = full * self.radio.airtime_s(batch_header + RESULTS_PER_PACKET * RESULT_RECORD_BYTES)
            if remaining:
                pending += self.radio.airtime_s(batch_header + remaining * RESULT_RECORD_BYTES)
            return self.edge_budget.balance - reserved - pending

        def fail_result(index: int, now: float, message: str) -> None:
            previous = output[index]["error_message"]
            output[index]["error_message"] = f"{previous}; {message}" if previous else message
            output[index]["result_time_s"] = now

        def enqueue_result(index: int, now: float) -> None:
            nonlocal result_records, peak_result_memory, dropped_results, peak_pending
            needed = (result_records + 1) * RESULT_RECORD_BYTES + batch_header
            if needed > self.result_queue_bytes:
                dropped_results += 1
                fail_result(index, now, "Result queue memory exhausted")
                return
            result_records += 1
            results_queue.append(index)
            output[index]["result_queued_s"] = now
            peak_result_memory = max(peak_result_memory, result_memory())
            peak_pending = max(peak_pending, len(queue) + len(results_queue) + int(current is not None))

        def enqueue_image(job: Job) -> None:
            nonlocal reserved, peak_pending, image_memory, peak_image_memory
            reserved += job.reserved_s
            image_memory += job.image_bytes
            peak_image_memory = max(peak_image_memory, image_memory)
            queue.append(job)
            peak_pending = max(peak_pending, len(queue) + len(results_queue) + int(current is not None))

        def pump(now: float) -> None:
            nonlocal current, result_packets, reserved
            if current is not None:
                return
            can_batch = len(results_queue) >= RESULTS_PER_PACKET or (
                results_queue and decisions_completed == len(self.edge_records))
            if can_batch:
                count = min(len(results_queue), RESULTS_PER_PACKET)
                size = batch_header + count * RESULT_RECORD_BYTES
                needed = self.radio.airtime_s(size)
                if self.edge_budget.balance >= needed:
                    indices = [results_queue.popleft() for _ in range(count)]
                    current = Job(indices[0], "result", [size], now, needed, result_indices=indices)
                    reserved += needed
                    result_packets += 1
                    for index in indices:
                        output[index]["result_packet_id"] = result_packets
                        output[index]["result_packet_count"] = count
                        output[index]["result_packet_bytes"] = size
                    schedule(now, "send")
                    return
                schedule(self.edge_budget.next_time(now, needed), "pump")
            if queue:
                if queue[0].ready_s > now:
                    schedule(queue[0].ready_s, "pump")
                else:
                    current = queue.popleft()
                    schedule(now, "send")

        processing_s = (self.timings.capture_s + self.timings.resize_s +
                        self.timings.preprocess_s + self.timings.inference_s)
        for index in range(len(self.edge_records)):
            schedule(index * self.interval_s + processing_s, "decision", index)
            output.append({})

        while events:
            now, _, kind, payload = heapq.heappop(events)
            if kind == "pump" and current is None and not queue and not results_queue:
                continue
            last_event_time = now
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
                confidence = confidence_from_probabilities(edge.get("probabilities"))
                options = image_options(image)
                image_size = 0
                packets: list[int] = []
                needed = (options[self.quality][1].airtime_s
                          if self.cloud_variants is None else None)
                candidates = (tuple(candidate for _, candidate in options.values())
                              if self.cloud_variants is not None else ())
                state = DecisionState(now, self.edge_budget.balance,
                                      available_budget(),
                                      self.receiver_budget.balance,
                                      len(queue) + len(results_queue) + int(current is not None), self.quality,
                                      image_memory, result_memory(),
                                      self.image_queue_bytes, self.result_queue_bytes,
                                      image_airtime_s=needed, budget_capacity_s=self.edge_budget.capacity_s,
                                      quality_candidates=candidates)
                choice = resolve_decision(self.policy, edge, confidence, state)
                selected_quality = choice.quality
                if selected_quality is not None:
                    if selected_quality not in options:
                        raise ValueError(f"Decision selected unavailable quality: {selected_quality}")
                    packets, candidate = options[selected_quality]
                    image_size, needed = candidate.image_bytes, candidate.airtime_s
                output[index] = {
                    "edge": edge, "edge_confidence": confidence, "quality": selected_quality,
                    "HI_decision": choice.offload, "offload_attempted": False, "offloaded": False,
                    "error_message": None, "result_delivered": False,
                    "classification_start_s": index * self.interval_s,
                    "decision_time_s": now, "result_time_s": None,
                    "edge_budget_at_decision_s": self.edge_budget.balance,
                    "available_budget_at_decision_s": available_budget(),
                    "image_airtime_at_decision_s": needed,
                    "image_queue_bytes_at_decision": image_memory,
                    "result_queue_bytes_at_decision": result_memory(),
                }
                conflicts = output[index].keys() & choice.diagnostics.keys()
                if conflicts:
                    raise ValueError(f"Policy diagnostics conflict with simulation fields: {sorted(conflicts)}")
                output[index].update(choice.diagnostics)
                decisions_completed += 1
                if choice.offload:
                    assert needed is not None and selected_quality is not None
                    if image_memory + image_size > self.image_queue_bytes:
                        memory_fallbacks += 1
                        output[index]["error_message"] = "Image queue memory exhausted"
                        enqueue_result(index, now)
                    elif available_budget() >= needed:
                        output[index]["offload_attempted"] = True
                        enqueue_image(Job(index, "image", packets, now + self.timings.encode(selected_quality),
                                          needed, image_bytes=image_size))
                    else:
                        budget_fallbacks += 1
                        output[index]["error_message"] = "Insufficient LoRa budget for image"
                        enqueue_result(index, now)
                else:
                    enqueue_result(index, now)
                pump(now)

            elif kind == "pump":
                pump(now)

            elif kind == "send":
                if current is None:
                    raise RuntimeError("Scheduled transmission has no active job")
                packet_airtime = self.radio.airtime_s(current.packets[current.packet_index])
                if current.attempt == 0:
                    if current.packet_index == 0:
                        if current.kind == "image":
                            output[current.index].setdefault("image_transfer_start_s", now)
                        else:
                            for index in current.result_indices:
                                output[index]["edge_result_transfer_start_s"] = now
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
                    ack_airtime = self.radio.airtime_s(ACK_BYTES)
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
                    if current.kind == "image":
                        queue.appendleft(current)
                        current = None
                        pump(now)
                    else:
                        schedule(now, "send")
                else:
                    job = current
                    reserved -= job.reserved_s
                    current = None
                    if job.kind == "image":
                        image_memory -= job.image_bytes
                        output[job.index]["error_message"] = "LoRa transmission failed due to packet loss"
                        enqueue_result(job.index, now)
                    else:
                        result_records -= len(job.result_indices)
                        for index in job.result_indices:
                            fail_result(index, now, "Edge result transmission failed due to packet loss")
                    pump(now)

            elif kind == "packet_done":
                if current is None:
                    raise RuntimeError("Packet completion has no active job")
                current.packet_index += 1
                current.attempt = 0
                if current.packet_index < len(current.packets):
                    queue.appendleft(current)
                    current = None
                    pump(now)
                else:
                    job = current
                    reserved -= job.reserved_s
                    current = None
                    if job.kind == "image":
                        image_memory -= job.image_bytes
                        output[job.index]["offloaded"] = True
                        output[job.index]["image_transfer_end_s"] = now
                        quality = output[job.index]["quality"]
                        output[job.index]["cloud"] = variants[quality][self.edge_records[job.index]["image"]]
                        schedule(now + self.timings.cloud(quality), "cloud_done", job.index)
                    else:
                        result_records -= len(job.result_indices)
                        for index in job.result_indices:
                            output[index]["result_delivered"] = True
                            output[index]["result_time_s"] = now
                            output[index]["prediction"] = output[index]["edge"]["prediction"]
                    trace_budget(now, True)
                    pump(now)

            elif kind == "cloud_done":
                output[payload]["result_delivered"] = True
                output[payload]["result_time_s"] = now
                output[payload]["prediction"] = output[payload]["cloud"]["prediction"]
            else:
                raise RuntimeError(f"Unknown event: {kind}")

        trace_budget(last_event_time, True)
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
            "budget_fallbacks": budget_fallbacks, "memory_fallbacks": memory_fallbacks,
            "failed_image_transfers": admitted - offloaded,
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
            "image_queue_capacity_bytes": self.image_queue_bytes,
            "result_queue_capacity_bytes": self.result_queue_bytes,
            "peak_image_queue_bytes": peak_image_memory,
            "peak_result_queue_bytes": peak_result_memory,
            "image_queue_final_bytes": image_memory,
            "result_queue_final_bytes": result_memory(),
            "result_packets": result_packets, "dropped_results": dropped_results,
            "duration_s": max((row["result_time_s"] for row in output), default=0.0),
            "edge_airtime_s": edge_airtime, "receiver_airtime_s": receiver_airtime,
            "edge_budget_final_s": self.edge_budget.balance,
            "receiver_budget_final_s": self.receiver_budget.balance,
            "retries": retries,
        }
        return output, summary, trace
