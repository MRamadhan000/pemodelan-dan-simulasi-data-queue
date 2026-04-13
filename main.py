import simpy
import random
import numpy as np

RANDOM_SEED = 42
NUM_SERVERS = 3
SERVICE_RATE = 7
SIM_TIME = 60


class PaymentSystem:

    def __init__(self, env, num_servers, service_rate):
        self.env = env
        self.server = simpy.Resource(env, num_servers)
        self.service_rate = service_rate
        self.total_service_time = 0

    def verify_payment(self):

        service_time = random.expovariate(self.service_rate)
        self.total_service_time += service_time

        yield self.env.timeout(service_time)


def payment_process(env, name, system, wait_times, process_times):

    arrival_time = env.now

    with system.server.request() as req:
        yield req

        wait = env.now - arrival_time
        wait_times.append(wait)

        yield env.process(system.verify_payment())

        process_times.append(env.now - arrival_time)


def generate_payments(env, system, arrival_rate, wait_times, process_times):

    i = 0

    while True:
        yield env.timeout(random.expovariate(arrival_rate))
        i += 1
        env.process(payment_process(env, f"Payment {i}", system, wait_times, process_times))


def run_simulation(arrival_rate):

    random.seed(RANDOM_SEED)

    env = simpy.Environment()

    wait_times = []
    process_times = []

    system = PaymentSystem(env, NUM_SERVERS, SERVICE_RATE)

    env.process(generate_payments(env, system, arrival_rate, wait_times, process_times))

    env.run(until=SIM_TIME)

    avg_wait = np.mean(wait_times)
    avg_process = np.mean(process_times)

    utilization = system.total_service_time / (NUM_SERVERS * SIM_TIME)

    return avg_wait, avg_process, utilization


scenarios = {
    "Low Traffic": 3,
    "Medium Traffic": 10,
    "High Traffic": 20,
    "Overload Traffic": 40
}

print("Digital Payment Verification Queue Simulation\n")

for scenario, rate in scenarios.items():

    avg_wait, avg_process, util = run_simulation(rate)

    print("Scenario:", scenario)
    print("Arrival Rate:", rate, "transactions/minute")
    print("Average Waiting Time:", round(avg_wait, 3), "minutes")
    print("Average Processing Time:", round(avg_process, 3), "minutes")
    print("Server Utilization:", round(util * 100, 2), "%")
    print("-" * 40)