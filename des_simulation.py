"""
Discrete-Event Simulation (DES) untuk Payment Verification System
Menggunakan SimPy library

Komponen Model:
- Entities: Payment Requests (Permintaan transaksi)
- Resources: Verification Servers (Server pemroses)
- System: Queue & Server State Management

Server States:
0: Idle (Kosong/Siap menerima transaksi)
1: Busy (Sedang memproses transaksi)
2: Maintenance (Sedang pemeliharaan terjadwal)
3: Down (Mogok/Gangguan teknis)
"""

import simpy
import numpy as np
import json
import pandas as pd
from dataclasses import dataclass, field
from typing import List, Dict, Tuple
from collections import defaultdict
import matplotlib.pyplot as plt
import seaborn as sns

# ============================================================================
# CONFIGURATION & DATA STRUCTURES
# ============================================================================

@dataclass
class SimulationParams:
    """Parameter simulasi yang dapat dikonfigurasi"""
    num_servers: int = 1
    lambda_arrival: float = 1.0  # Arrival rate (transaksi/menit)
    mu_service: float = 1.5      # Service rate (transaksi/menit)
    beta_complexity: float = 0.0005  # Faktor kompleksitas transaksi
    sim_duration: float = 480.0  # Durasi simulasi (menit)
    maintenance_interval: float = 120.0  # Interval maintenance (menit)
    maintenance_duration: float = 10.0   # Durasi maintenance (menit)
    failure_rate: float = 0.01  # Tingkat kegagalan server acak
    scenario_name: str = "Baseline"
    

@dataclass
class Transaction:
    """Atribut entitas: Payment Request"""
    id: str
    arrival_time: float
    amount: float
    queue_entry_time: float = 0.0
    service_start_time: float = 0.0
    service_end_time: float = 0.0
    status: str = "WAITING"  # WAITING, PROCESSING, COMPLETED, REJECTED
    server_id: int = -1
    waiting_time: float = 0.0
    service_time: float = 0.0
    total_time: float = 0.0


@dataclass
class SimulationMetrics:
    """Metrik hasil simulasi"""
    total_transactions: int = 0
    completed_transactions: int = 0
    rejected_transactions: int = 0
    total_waiting_time: float = 0.0
    total_service_time: float = 0.0
    total_system_time: float = 0.0
    queue_lengths: List[int] = field(default_factory=list)
    server_utilization: Dict[int, float] = field(default_factory=dict)
    server_downtimes: Dict[int, float] = field(default_factory=lambda: defaultdict(float))
    max_queue_length: int = 0
    transactions_log: List[Dict] = field(default_factory=list)
    
    def __post_init__(self):
        self.server_downtimes = defaultdict(float)
    
    def calculate_averages(self) -> Dict:
        """Hitung metrik rata-rata"""
        avg_waiting = self.total_waiting_time / self.completed_transactions if self.completed_transactions > 0 else 0
        avg_service = self.total_service_time / self.completed_transactions if self.completed_transactions > 0 else 0
        avg_system = self.total_system_time / self.completed_transactions if self.completed_transactions > 0 else 0
        success_rate = (self.completed_transactions / self.total_transactions * 100) if self.total_transactions > 0 else 0
        
        return {
            'avg_waiting_time': avg_waiting,
            'avg_service_time': avg_service,
            'avg_system_time': avg_system,
            'success_rate': success_rate,
            'completed': self.completed_transactions,
            'rejected': self.rejected_transactions,
            'total': self.total_transactions,
            'max_queue': self.max_queue_length
        }


class VerificationServer:
    """Sumber daya: Server Verifikasi dengan tracking state"""
    
    def __init__(self, env: simpy.Environment, server_id: int, params: SimulationParams):
        self.env = env
        self.server_id = server_id
        self.params = params
        self.resource = simpy.Resource(env, capacity=1)
        self.state = 0  # 0: Idle, 1: Busy, 2: Maintenance, 3: Down
        self.active_transaction: Transaction = None
        self.downtime_start = None
        self.total_downtime = 0.0
        self.total_busy_time = 0.0
        
    def is_available(self) -> bool:
        """Cek apakah server tersedia (tidak down/maintenance)"""
        return self.state in [0, 1]  # Available jika Idle atau Busy
    
    def set_state(self, new_state: int):
        """Set state server"""
        if new_state == 3 and self.state != 3:  # Server down
            self.downtime_start = self.env.now
        elif new_state != 3 and self.state == 3:  # Server kembali normal
            self.total_downtime += self.env.now - self.downtime_start
        
        self.state = new_state


class PaymentVerificationSystem:
    """Main Simulation Environment"""
    
    def __init__(self, params: SimulationParams):
        self.env = simpy.Environment()
        self.params = params
        self.servers: List[VerificationServer] = [
            VerificationServer(self.env, i, params)
            for i in range(params.num_servers)
        ]
        self.queue: List[Transaction] = []
        self.metrics = SimulationMetrics()
        self.transactions_data: List[Transaction] = []
        
    def load_historical_data(self, filepath: str) -> Tuple[float, float, float]:
        """
        Load data historis dan hitung parameter dasar
        Return: (lambda, mu, beta)
        """
        with open(filepath, 'r') as f:
            data = json.load(f)
        
        # Filter hanya transaksi yang SUCCESS
        successful_transactions = [t for t in data if t['status'] == 'SUCCESS']
        
        if not successful_transactions:
            return self.params.lambda_arrival, self.params.mu_service, self.params.beta_complexity
        
        # Hitung lambda (arrival rate)
        interarrival_times = [t['interarrival_menit'] for t in successful_transactions]
        avg_interarrival = np.mean(interarrival_times)
        lambda_rate = 1.0 / avg_interarrival if avg_interarrival > 0 else 1.0
        
        # Hitung mu (service rate)
        service_times = [t['service_time_menit'] for t in successful_transactions]
        avg_service_time = np.mean(service_times)
        mu_rate = 1.0 / avg_service_time if avg_service_time > 0 else 1.5
        
        # Hitung beta (complexity factor) menggunakan regresi sederhana
        amounts = np.array([t['transaction_amount_usd'] for t in successful_transactions])
        service_times_array = np.array(service_times)
        
        # Normalisasi amount ke 0-1 range
        if amounts.max() > 0:
            amounts_norm = amounts / amounts.max()
            # Beta adalah slope dari regresi: service_time ~ base_service + beta * amount
            if len(amounts_norm) > 1:
                beta = np.cov(amounts_norm, service_times_array)[0, 1] / (np.var(amounts_norm) + 1e-10)
                beta = max(0, beta * 0.001)  # Skalakan ke range yang masuk akal
            else:
                beta = 0.0005
        else:
            beta = 0.0005
        
        print(f"\n📊 Data Historis Loaded:")
        print(f"   - Transaksi sukses: {len(successful_transactions)}")
        print(f"   - Lambda (λ): {lambda_rate:.4f} transaksi/menit")
        print(f"   - Mu (μ): {mu_rate:.4f} transaksi/menit")
        print(f"   - Beta (β): {beta:.6f}")
        
        return lambda_rate, mu_rate, beta
    
    def transaction_arrival(self, transaction_id: int):
        """Process: Kedatangan transaksi (Payment Request)"""
        while True:
            # Generate waktu kedatangan berikutnya (exponential distribution)
            inter_arrival = np.random.exponential(1.0 / self.params.lambda_arrival)
            yield self.env.timeout(inter_arrival)
            
            # Buat transaksi baru
            arrival_time = self.env.now
            amount = np.random.exponential(500) + 10  # Transaction amount
            
            transaction = Transaction(
                id=f"T{transaction_id:06d}",
                arrival_time=arrival_time,
                amount=amount
            )
            
            self.metrics.total_transactions += 1
            transaction_id += 1
            
            # Masukkan ke sistem
            self.env.process(self.transaction_process(transaction))
    
    def transaction_process(self, transaction: Transaction):
        """Process: Pemrosesan transaksi di dalam sistem"""
        transaction.queue_entry_time = self.env.now
        
        # Cari server yang tersedia
        while True:
            available_servers = [s for s in self.servers if s.is_available()]
            
            if available_servers:
                # Ambil server dengan antrian terpendek (load balancing)
                server = min(available_servers, key=lambda s: len(self.queue))
                break
            
            # Jika tidak ada server tersedia, tunggu
            self.queue.append(transaction)
            self.metrics.max_queue_length = max(self.metrics.max_queue_length, len(self.queue))
            yield self.env.timeout(0.1)
            self.queue.remove(transaction)
        
        # Transaksi mulai diproses
        transaction.status = "PROCESSING"
        transaction.server_id = server.server_id
        transaction.waiting_time = self.env.now - transaction.queue_entry_time
        transaction.service_start_time = self.env.now
        
        # Hitung service time dengan formula: Ws = Exponential(μ) × (1 + β × TA)
        base_service_time = np.random.exponential(1.0 / self.params.mu_service)
        complexity_factor = 1.0 + self.params.beta_complexity * (transaction.amount / 1000.0)
        service_time = base_service_time * complexity_factor
        
        transaction.service_time = service_time
        server.set_state(1)  # Set server to BUSY
        server.active_transaction = transaction
        server.total_busy_time += service_time
        
        try:
            yield self.env.timeout(service_time)
            
            # Transaksi selesai
            transaction.status = "COMPLETED"
            transaction.service_end_time = self.env.now
            transaction.total_time = transaction.service_end_time - transaction.arrival_time
            
            self.metrics.completed_transactions += 1
            self.metrics.total_waiting_time += transaction.waiting_time
            self.metrics.total_service_time += transaction.service_time
            self.metrics.total_system_time += transaction.total_time
            
        except simpy.Interrupt:
            # Transaksi ditolak karena server down
            transaction.status = "REJECTED"
            self.metrics.rejected_transactions += 1
        
        # Transaksi selesai diproses, server kembali Idle
        if server.state == 1:
            server.set_state(0)
        server.active_transaction = None
        
        # Log transaksi
        self.metrics.transactions_log.append({
            'transaction_id': transaction.id,
            'arrival_time': transaction.arrival_time,
            'queue_entry_time': transaction.queue_entry_time,
            'service_start_time': transaction.service_start_time,
            'service_end_time': transaction.service_end_time,
            'waiting_time': transaction.waiting_time,
            'service_time': transaction.service_time,
            'total_time': transaction.total_time,
            'amount': transaction.amount,
            'server_id': transaction.server_id,
            'status': transaction.status
        })
    
    def server_maintenance_process(self, server: VerificationServer):
        """Process: Maintenance terjadwal pada server"""
        # Jika interval maintenance sangat tinggi, skip
        if self.params.maintenance_interval > 10000:
            yield self.env.timeout(99999999)
            return
        
        yield self.env.timeout(self.params.maintenance_interval)
        
        while True:
            # Server mulai maintenance
            server.set_state(2)  # MAINTENANCE
            
            # Jika ada transaksi yang sedang diproses, interrupt
            if server.active_transaction:
                server.active_transaction.status = "REJECTED"
                self.metrics.rejected_transactions += 1
                self.metrics.completed_transactions -= 1
            
            # Tunggu selama durasi maintenance
            yield self.env.timeout(self.params.maintenance_duration)
            
            # Setelah maintenance, server kembali normal
            server.set_state(0)
            
            # Tunggu sampai interval maintenance berikutnya
            yield self.env.timeout(self.params.maintenance_interval)
    
    def random_failure_process(self, server: VerificationServer):
        """Process: Server failure acak (Down state)"""
        # Jika tidak ada failure_rate, skip proses ini
        if self.params.failure_rate <= 0:
            yield self.env.timeout(99999999)
            return
        
        while True:
            # Hitung waktu sampai failure menggunakan exponential distribution
            time_to_failure = np.random.exponential(1.0 / self.params.failure_rate)
            yield self.env.timeout(time_to_failure)
            
            # Server down
            if server.state != 2:  # Tidak down jika sedang maintenance
                server.set_state(3)
                
                # Reject transaksi yang sedang diproses
                if server.active_transaction:
                    server.active_transaction.status = "REJECTED"
                    self.metrics.rejected_transactions += 1
                    self.metrics.completed_transactions -= 1
                
                # Durasi downtime (30-120 menit)
                downtime = np.random.uniform(30, 120)
                yield self.env.timeout(downtime)
                
                # Server kembali normal
                server.set_state(0)
    
    def run(self):
        """Jalankan simulasi"""
        print(f"\n🚀 Menjalankan simulasi: {self.params.scenario_name}")
        print(f"   Parameters:")
        print(f"   - Num Servers: {self.params.num_servers}")
        print(f"   - Lambda (λ): {self.params.lambda_arrival:.4f}")
        print(f"   - Mu (μ): {self.params.mu_service:.4f}")
        print(f"   - Beta (β): {self.params.beta_complexity:.6f}")
        print(f"   - Durasi: {self.params.sim_duration} menit")
        
        # Mulai processes
        self.env.process(self.transaction_arrival(1))
        
        for i, server in enumerate(self.servers):
            self.env.process(self.server_maintenance_process(server))
            self.env.process(self.random_failure_process(server))
        
        # Jalankan simulasi
        self.env.run(until=self.params.sim_duration)
        
        # Hitung server utilization
        for i, server in enumerate(self.servers):
            utilization = (server.total_busy_time / self.params.sim_duration) * 100
            self.metrics.server_utilization[i] = utilization
        
        return self.metrics


# ============================================================================
# SKENARIO SIMULASI
# ============================================================================

def scenario_baseline(data_path: str) -> Tuple[SimulationParams, SimulationMetrics]:
    """
    SKENARIO 1: BASELINE (Trafik Normal tanpa Gangguan)
    
    Kondisi:
    - Parameter standar dari data historis
    - 1 server yang beroperasi normal
    - Tidak ada maintenance/failure acak
    """
    print("\n" + "="*80)
    print("SKENARIO 1: BASELINE - Trafik Normal tanpa Gangguan")
    print("="*80)
    
    params = SimulationParams(
        num_servers=1,
        sim_duration=480.0,
        scenario_name="Baseline - Normal Traffic"
    )
    
    system = PaymentVerificationSystem(params)
    lambda_rate, mu_rate, beta = system.load_historical_data(data_path)
    params.lambda_arrival = lambda_rate
    params.mu_service = mu_rate
    params.beta_complexity = beta
    params.failure_rate = 0.0  # Tidak ada failure
    params.maintenance_interval = 999999  # Tidak ada maintenance
    
    system.params = params
    system.servers[0].total_downtime = 0
    
    metrics = system.run()
    
    averages = metrics.calculate_averages()
    print(f"\n📈 HASIL BASELINE:")
    print(f"   ✓ Total Transaksi: {averages['total']}")
    print(f"   ✓ Transaksi Sukses: {averages['completed']}")
    print(f"   ✓ Transaksi Ditolak: {averages['rejected']}")
    print(f"   ✓ Success Rate: {averages['success_rate']:.2f}%")
    print(f"   ✓ Rata-rata Waktu Tunggu: {averages['avg_waiting_time']:.4f} menit")
    print(f"   ✓ Rata-rata Service Time: {averages['avg_service_time']:.4f} menit")
    print(f"   ✓ Rata-rata Total Waktu Sistem: {averages['avg_system_time']:.4f} menit")
    print(f"   ✓ Max Queue Length: {averages['max_queue']}")
    print(f"   ✓ Server Utilization: {metrics.server_utilization.get(0, 0):.2f}%")
    
    return params, metrics


def scenario_reactive(data_path: str) -> Tuple[SimulationParams, SimulationMetrics]:
    """
    SKENARIO 2: REACTIVE (Lonjakan Trafik / Flash Sale)
    
    Kondisi:
    - Arrival rate ditingkatkan 4x lipat (simulasi Flash Sale)
    - 1 server
    - Tanpa maintenance/failure
    """
    print("\n" + "="*80)
    print("SKENARIO 2: REACTIVE - Lonjakan Trafik (Flash Sale / Jam Gajian)")
    print("="*80)
    
    params = SimulationParams(
        num_servers=1,
        sim_duration=480.0,
        scenario_name="Reactive - Traffic Surge (4x)"
    )
    
    system = PaymentVerificationSystem(params)
    lambda_rate, mu_rate, beta = system.load_historical_data(data_path)
    params.lambda_arrival = lambda_rate * 4.0  # SURGE 4x
    params.mu_service = mu_rate
    params.beta_complexity = beta
    params.failure_rate = 0.0
    params.maintenance_interval = 999999
    
    system.params = params
    
    metrics = system.run()
    
    averages = metrics.calculate_averages()
    print(f"\n📈 HASIL REACTIVE:")
    print(f"   ✓ Total Transaksi: {averages['total']}")
    print(f"   ✓ Transaksi Sukses: {averages['completed']}")
    print(f"   ✓ Transaksi Ditolak: {averages['rejected']}")
    print(f"   ✓ Success Rate: {averages['success_rate']:.2f}%")
    print(f"   ✓ Rata-rata Waktu Tunggu: {averages['avg_waiting_time']:.4f} menit")
    print(f"   ✓ Rata-rata Service Time: {averages['avg_service_time']:.4f} menit")
    print(f"   ✓ Rata-rata Total Waktu Sistem: {averages['avg_system_time']:.4f} menit")
    print(f"   ✓ Max Queue Length: {averages['max_queue']}")
    print(f"   ✓ Server Utilization: {metrics.server_utilization.get(0, 0):.2f}%")
    print(f"\n⚠️  BOTTLENECK ANALYSIS:")
    if averages['success_rate'] < 80:
        print(f"   ⚠️  SUCCESS RATE RENDAH! Sistem tidak mampu menangani beban surging.")
    if averages['avg_waiting_time'] > 10:
        print(f"   ⚠️  WAITING TIME TINGGI! Antrian menumpuk parah.")
    
    return params, metrics


def scenario_preventive(data_path: str) -> Tuple[SimulationParams, SimulationMetrics]:
    """
    SKENARIO 3: PREVENTIVE (Pemeliharaan Terjadwal)
    
    Kondisi:
    - Parameter normal dari data
    - 2 servers untuk redundancy
    - Maintenance terjadwal setiap 2 jam (120 menit) selama 10 menit
    - Random failure masih mungkin
    """
    print("\n" + "="*80)
    print("SKENARIO 3: PREVENTIVE - Pemeliharaan Terjadwal")
    print("="*80)
    
    params = SimulationParams(
        num_servers=2,
        sim_duration=480.0,
        maintenance_interval=120.0,  # Setiap 2 jam
        maintenance_duration=10.0,
        failure_rate=0.002,  # Rendah tapi masih ada
        scenario_name="Preventive - Scheduled Maintenance"
    )
    
    system = PaymentVerificationSystem(params)
    lambda_rate, mu_rate, beta = system.load_historical_data(data_path)
    params.lambda_arrival = lambda_rate
    params.mu_service = mu_rate
    params.beta_complexity = beta
    
    system.params = params
    
    metrics = system.run()
    
    averages = metrics.calculate_averages()
    print(f"\n📈 HASIL PREVENTIVE:")
    print(f"   ✓ Total Transaksi: {averages['total']}")
    print(f"   ✓ Transaksi Sukses: {averages['completed']}")
    print(f"   ✓ Transaksi Ditolak: {averages['rejected']}")
    print(f"   ✓ Success Rate: {averages['success_rate']:.2f}%")
    print(f"   ✓ Rata-rata Waktu Tunggu: {averages['avg_waiting_time']:.4f} menit")
    print(f"   ✓ Rata-rata Service Time: {averages['avg_service_time']:.4f} menit")
    print(f"   ✓ Rata-rata Total Waktu Sistem: {averages['avg_system_time']:.4f} menit")
    print(f"   ✓ Max Queue Length: {averages['max_queue']}")
    total_util = sum(metrics.server_utilization.values()) / len(metrics.server_utilization) if metrics.server_utilization else 0
    print(f"   ✓ Rata-rata Server Utilization: {total_util:.2f}%")
    
    return params, metrics


def scenario_extreme(data_path: str) -> Tuple[SimulationParams, SimulationMetrics]:
    """
    SKENARIO 4: EXTREME FAILURE (Distorsi Beban & Server Down)
    
    Kondisi:
    - Trafik surging (4x lipat) seperti Skenario 2
    - 1 server (tanpa redundancy)
    - High failure rate untuk menguji worst case
    - Increased complexity factor untuk transaksi bernilai besar
    """
    print("\n" + "="*80)
    print("SKENARIO 4: EXTREME - Distorsi Beban & Server Down")
    print("="*80)
    
    params = SimulationParams(
        num_servers=1,
        sim_duration=480.0,
        failure_rate=0.01,  # 1% failure rate per menit
        scenario_name="Extreme - High Load + Random Failures"
    )
    
    system = PaymentVerificationSystem(params)
    lambda_rate, mu_rate, beta = system.load_historical_data(data_path)
    params.lambda_arrival = lambda_rate * 4.0  # SURGE 4x
    params.mu_service = mu_rate
    params.beta_complexity = beta * 3.0  # COMPLEXITY 3x lebih tinggi
    
    system.params = params
    
    metrics = system.run()
    
    averages = metrics.calculate_averages()
    print(f"\n📈 HASIL EXTREME:")
    print(f"   ✓ Total Transaksi: {averages['total']}")
    print(f"   ✓ Transaksi Sukses: {averages['completed']}")
    print(f"   ✓ Transaksi Ditolak: {averages['rejected']}")
    print(f"   ✓ Success Rate: {averages['success_rate']:.2f}%")
    print(f"   ✓ Rata-rata Waktu Tunggu: {averages['avg_waiting_time']:.4f} menit")
    print(f"   ✓ Rata-rata Service Time: {averages['avg_service_time']:.4f} menit")
    print(f"   ✓ Rata-rata Total Waktu Sistem: {averages['avg_system_time']:.4f} menit")
    print(f"   ✓ Max Queue Length: {averages['max_queue']}")
    print(f"   ✓ Server Utilization: {metrics.server_utilization.get(0, 0):.2f}%")
    
    total_downtime = sum(metrics.server_downtimes.values())
    print(f"   ✓ Total Server Downtime: {total_downtime:.2f} menit")
    
    print(f"\n🔴 BREAKDOWN POINT ANALYSIS:")
    if averages['success_rate'] < 50:
        print(f"   🔴 SISTEM GAGAL! Success rate di bawah 50%")
    if averages['max_queue'] > 100:
        print(f"   🔴 BOTTLENECK EKSTREM! Queue panjang >100 transaksi")
    
    return params, metrics


# ============================================================================
# VISUALIZATION & REPORTING
# ============================================================================

def create_comparison_report(results: Dict[str, Tuple[SimulationParams, SimulationMetrics]]) -> pd.DataFrame:
    """Buat tabel perbandingan semua skenario"""
    print("\n" + "="*80)
    print("COMPARISON TABLE - SEMUA SKENARIO")
    print("="*80)
    
    rows = []
    for scenario_name, (params, metrics) in results.items():
        averages = metrics.calculate_averages()
        rows.append({
            'Scenario': scenario_name,
            'Num_Servers': params.num_servers,
            'Lambda': f"{params.lambda_arrival:.4f}",
            'Total_Tx': averages['total'],
            'Success': averages['completed'],
            'Rejected': averages['rejected'],
            'Success_Rate_%': f"{averages['success_rate']:.2f}",
            'Avg_Wait_min': f"{averages['avg_waiting_time']:.4f}",
            'Avg_Service_min': f"{averages['avg_service_time']:.4f}",
            'Avg_Total_min': f"{averages['avg_system_time']:.4f}",
            'Max_Queue': averages['max_queue']
        })
    
    df = pd.DataFrame(rows)
    print(df.to_string(index=False))
    return df


def plot_comparison_charts(results: Dict[str, Tuple[SimulationParams, SimulationMetrics]]):
    """Buat visualisasi perbandingan antar skenario"""
    
    # Prepare data
    scenarios = list(results.keys())
    success_rates = []
    avg_waits = []
    avg_systems = []
    max_queues = []
    
    for scenario_name, (params, metrics) in results.items():
        averages = metrics.calculate_averages()
        success_rates.append(averages['success_rate'])
        avg_waits.append(averages['avg_waiting_time'])
        avg_systems.append(averages['avg_system_time'])
        max_queues.append(averages['max_queue'])
    
    # Create figure with subplots
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.suptitle('Discrete-Event Simulation - Perbandingan Skenario', fontsize=16, fontweight='bold')
    
    # Plot 1: Success Rate
    axes[0, 0].bar(scenarios, success_rates, color=['green', 'orange', 'blue', 'red'], alpha=0.7)
    axes[0, 0].set_ylabel('Success Rate (%)', fontsize=11)
    axes[0, 0].set_title('Success Rate Comparison', fontweight='bold')
    axes[0, 0].set_ylim([0, 105])
    for i, v in enumerate(success_rates):
        axes[0, 0].text(i, v + 2, f'{v:.1f}%', ha='center', fontweight='bold')
    axes[0, 0].tick_params(axis='x', rotation=45)
    
    # Plot 2: Average Waiting Time
    axes[0, 1].bar(scenarios, avg_waits, color=['green', 'orange', 'blue', 'red'], alpha=0.7)
    axes[0, 1].set_ylabel('Waktu Tunggu (menit)', fontsize=11)
    axes[0, 1].set_title('Average Waiting Time Comparison', fontweight='bold')
    for i, v in enumerate(avg_waits):
        axes[0, 1].text(i, v + 0.5, f'{v:.2f}', ha='center', fontweight='bold')
    axes[0, 1].tick_params(axis='x', rotation=45)
    
    # Plot 3: Average Total System Time
    axes[1, 0].bar(scenarios, avg_systems, color=['green', 'orange', 'blue', 'red'], alpha=0.7)
    axes[1, 0].set_ylabel('Total Waktu Sistem (menit)', fontsize=11)
    axes[1, 0].set_title('Average System Time Comparison', fontweight='bold')
    for i, v in enumerate(avg_systems):
        axes[1, 0].text(i, v + 1, f'{v:.2f}', ha='center', fontweight='bold')
    axes[1, 0].tick_params(axis='x', rotation=45)
    
    # Plot 4: Max Queue Length
    axes[1, 1].bar(scenarios, max_queues, color=['green', 'orange', 'blue', 'red'], alpha=0.7)
    axes[1, 1].set_ylabel('Queue Length', fontsize=11)
    axes[1, 1].set_title('Maximum Queue Length Comparison', fontweight='bold')
    for i, v in enumerate(max_queues):
        axes[1, 1].text(i, v + 2, str(int(v)), ha='center', fontweight='bold')
    axes[1, 1].tick_params(axis='x', rotation=45)
    
    plt.tight_layout()
    plt.savefig('datav2/des_simulation_comparison.png', dpi=300, bbox_inches='tight')
    print("\n✅ Chart saved: datav2/des_simulation_comparison.png")
    plt.show()


def save_detailed_results(results: Dict[str, Tuple[SimulationParams, SimulationMetrics]]):
    """Simpan hasil detail ke file CSV"""
    all_logs = []
    
    for scenario_name, (params, metrics) in results.items():
        for log in metrics.transactions_log:
            log['scenario'] = scenario_name
            all_logs.append(log)
    
    df = pd.DataFrame(all_logs)
    df.to_csv('datav2/des_simulation_transactions.csv', index=False)
    print("✅ Transaction details saved: datav2/des_simulation_transactions.csv")
    
    # Summary stats
    summary = []
    for scenario_name, (params, metrics) in results.items():
        averages = metrics.calculate_averages()
        summary.append({
            'Scenario': scenario_name,
            'Num_Servers': params.num_servers,
            'Lambda': params.lambda_arrival,
            'Mu': params.mu_service,
            'Beta': params.beta_complexity,
            'Total_Transactions': averages['total'],
            'Completed': averages['completed'],
            'Rejected': averages['rejected'],
            'Success_Rate_%': averages['success_rate'],
            'Avg_Waiting_Time_min': averages['avg_waiting_time'],
            'Avg_Service_Time_min': averages['avg_service_time'],
            'Avg_System_Time_min': averages['avg_system_time'],
            'Max_Queue_Length': averages['max_queue']
        })
    
    summary_df = pd.DataFrame(summary)
    summary_df.to_csv('datav2/des_simulation_summary.csv', index=False)
    print("✅ Summary statistics saved: datav2/des_simulation_summary.csv")


# ============================================================================
# MAIN EXECUTION
# ============================================================================

if __name__ == "__main__":
    print("\n" + "="*80)
    print("DISCRETE-EVENT SIMULATION (DES) - PAYMENT VERIFICATION SYSTEM")
    print("="*80)
    
    data_path = "datav2/data.json"
    
    # Set random seed untuk reproducibility
    np.random.seed(42)
    
    # Jalankan semua skenario
    results = {}
    
    print("\n⏳ Running Scenario 1...")
    results['Baseline'] = scenario_baseline(data_path)
    
    print("\n⏳ Running Scenario 2...")
    results['Reactive'] = scenario_reactive(data_path)
    
    print("\n⏳ Running Scenario 3...")
    results['Preventive'] = scenario_preventive(data_path)
    
    print("\n⏳ Running Scenario 4...")
    results['Extreme'] = scenario_extreme(data_path)
    
    # Generate reports
    comparison_df = create_comparison_report(results)
    plot_comparison_charts(results)
    save_detailed_results(results)
    
    print("\n" + "="*80)
    print("✅ SIMULASI SELESAI!")
    print("="*80)
    print("\n📊 Output Files:")
    print("   - datav2/des_simulation_comparison.png")
    print("   - datav2/des_simulation_transactions.csv")
    print("   - datav2/des_simulation_summary.csv")
