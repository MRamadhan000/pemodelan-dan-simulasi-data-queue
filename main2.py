import simpy
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

# =========================
# CONFIG
# =========================
NUM_SERVERS = 3
SIM_TIME = 600  # detik (10 menit)

# Server Downtime Configuration (dalam detik)
# EDIT INI UNTUK MENGUBAH KAPAN SERVER DOWN, BERAPA LAMA, DAN SERVER MANA YG DOWN
DOWN_START_TIME = 180  # Server down dimulai di detik ke-180 (menit 3:00)
DOWN_DURATION = 120    # Down selama 120 detik (2 menit, sampai menit 5:00)
DOWN_SERVER_ID = 1     # Server mana yang down? (1, 2, atau 3)

# Contoh konfig lain:
# DOWN_START_TIME = 120   # Mulai menit ke-2
# DOWN_DURATION = 60      # Down 1 menit
# DOWN_SERVER_ID = 2      # Server 2 yang down
# Hasil: Server 2 down dari 02:00 - 03:00
#
# DOWN_START_TIME = 300   # Mulai menit ke-5 
# DOWN_DURATION = 150     # Down 2.5 menit
# DOWN_SERVER_ID = 3      # Server 3 yang down
# Hasil: Server 3 down dari 05:00 - 07:30

# =========================
# LOAD DATASET
# =========================
def load_data(file):
    df = pd.read_csv(file)
    df['timestamp'] = pd.to_timedelta(df['timestamp']).dt.total_seconds()
    return df


# =========================
# SYSTEM
# =========================
class PaymentSystem:
    def __init__(self, env, num_servers):
        self.env = env
        self.num_servers = num_servers
        self.server = simpy.Resource(env, num_servers)
        self.total_service_time = 0

    def get_service_time(self, amount):
        # 💰 berdasarkan nominal
        if amount < 1_000_000:
            rate = 10
        elif amount < 10_000_000:
            rate = 6
        else:
            rate = 2

        service_time = np.random.exponential(1 / rate)
        self.total_service_time += service_time
        return service_time


# =========================
# PROCESS
# =========================
def payment_process(env, system, arrival_time, amount, wait_times, process_times):

    yield env.timeout(arrival_time - env.now)

    start_time = env.now

    with system.server.request() as req:
        yield req

        wait = env.now - start_time
        wait_times.append(wait)

        service_time = system.get_service_time(amount)
        yield env.timeout(service_time)

        process_times.append(env.now - start_time)


# =========================
# SERVER DOWN SCENARIO
# =========================
def server_down(env, system, down_start, down_duration, server_id):
    """
    down_start: waktu mulai downtime (dalam detik)
    down_duration: durasi downtime (dalam detik)
    server_id: server mana yang down (1, 2, atau 3)
    
    Mengurangi kapasitas server secara virtual dengan membuat Resource baru
    """
    yield env.timeout(down_start)
    
    mins = int(down_start) // 60
    secs = int(down_start) % 60
    print(f">>> SERVER {server_id} DOWN at {mins:02d}:{secs:02d}")
    
    # Create new resource dengan kapasitas berkurang
    system.server = simpy.Resource(env, system.num_servers - 1)

    yield env.timeout(down_duration)
    
    recovery_time = down_start + down_duration
    mins = int(recovery_time) // 60
    secs = int(recovery_time) % 60
    print(f">>> SERVER {server_id} RECOVERY at {mins:02d}:{secs:02d}")
    
    # Restore full capacity
    system.server = simpy.Resource(env, system.num_servers)


# =========================
# RUN SIMULATION
# =========================
def run_simulation(file, with_down=False, down_start=None, down_duration=None, down_server=None):

    df = load_data(file)
    env = simpy.Environment()
    system = PaymentSystem(env, NUM_SERVERS)

    wait_times = []
    process_times = []

    for _, row in df.iterrows():
        env.process(payment_process(
            env,
            system,
            row['timestamp'],
            row['amount'],
            wait_times,
            process_times
        ))

    if with_down and down_start is not None and down_duration is not None and down_server is not None:
        env.process(server_down(env, system, down_start, down_duration, down_server))

    env.run(until=SIM_TIME)

    avg_wait = np.mean(wait_times) if wait_times else 0
    avg_process = np.mean(process_times) if process_times else 0
    utilization = system.total_service_time / (NUM_SERVERS * SIM_TIME)

    return wait_times, process_times, avg_wait, avg_process, utilization


# =========================
# SCENARIOS
# =========================
# Format: (data_file, with_downtime, down_start_time, down_duration, down_server_id)
scenarios = {
    "Normal": ("data/normal.csv", False, None, None, None),
    "High Traffic": ("data/high.csv", False, None, None, None),
    "Overload": ("data/overload.csv", False, None, None, None),
    "Server Down": ("data/server_down.csv", True, DOWN_START_TIME, DOWN_DURATION, DOWN_SERVER_ID),
    "Mixed": ("data/mixed.csv", False, None, None, None)
}

print("Digital Payment Verification Simulation (Enhanced)\n")

results = {}

# =========================
# RUN + PRINT OUTPUT
# =========================
for name, scenario_config in scenarios.items():
    
    file = scenario_config[0]
    with_down = scenario_config[1]
    down_start = scenario_config[2]
    down_duration = scenario_config[3]
    down_server = scenario_config[4]

    wait, process, avg_wait, avg_process, util = run_simulation(file, with_down, down_start, down_duration, down_server)

    results[name] = {
        "wait": wait,
        "process": process,
        "avg_wait": avg_wait,
        "avg_process": avg_process,
        "util": util
    }

    print("Scenario:", name)
    if with_down:
        mins_start = int(down_start) // 60
        secs_start = int(down_start) % 60
        mins_end = int(down_start + down_duration) // 60
        secs_end = int(down_start + down_duration) % 60
        print(f"  (Server {down_server} down: {mins_start:02d}:{secs_start:02d} - {mins_end:02d}:{secs_end:02d})")
    print("Average Waiting Time:", round(avg_wait, 3), "seconds")
    print("Average Processing Time:", round(avg_process, 3), "seconds")
    print("Server Utilization:", round(util * 100, 2), "%")
    print("-" * 40)


# =========================
# 📊 GRAPH 1: AVG WAIT TIME
# =========================
plt.figure()
names = list(results.keys())
avg_waits = [results[n]["avg_wait"] for n in names]

plt.bar(names, avg_waits)
plt.title("Average Waiting Time per Scenario")
plt.xlabel("Scenario")
plt.ylabel("Waiting Time (seconds)")
plt.xticks(rotation=30)
plt.show()


# =========================
# 📊 GRAPH 2: DISTRIBUTION
# =========================
plt.figure()

for name in results:
    plt.hist(results[name]["wait"], bins=20, alpha=0.5, label=name)

plt.title("Waiting Time Distribution")
plt.xlabel("Waiting Time (seconds)")
plt.ylabel("Frequency")
plt.legend()
plt.show()