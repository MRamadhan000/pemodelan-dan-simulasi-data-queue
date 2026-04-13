import pandas as pd
import numpy as np

np.random.seed(42)

# Amounts yang akan digunakan
amounts = [250000, 500000, 800000, 1000000, 2000000, 3000000, 6000000, 7500000, 9000000, 11000000, 12000000, 15000000, 20000000, 25000000]

def generate_transactions(arrival_intervals_list, scenario_name):
    """Generate dari array timestamps"""
    selected_amounts = np.random.choice(amounts, len(arrival_intervals_list))
    
    times_str = []
    for ts in arrival_intervals_list:
        if ts <= 600:  # hanya dalam 600 detik
            total_secs = int(ts)
            mins = total_secs // 60
            secs = total_secs % 60
            times_str.append(f"00:{mins:02d}:{secs:02d}")
    
    df = pd.DataFrame({
        'timestamp': times_str[:len(times_str)],
        'amount': selected_amounts[:len(times_str)]
    })
    
    df.to_csv(f'data/{scenario_name}.csv', index=False)
    print(f"✓ {scenario_name}.csv: {len(df)} transactions")
    return df

# NORMAL: 50% utilization - butuh ~5.5 transaksi per detik
print("Generating datasets...\n")
inter_arrivals = np.random.exponential(0.18, 3500)  # ~5.5 transaksi per detik
timestamps = np.cumsum(inter_arrivals)
generate_transactions(timestamps, 'normal')

# HIGH TRAFFIC: untuk 90% utilization
inter_arrivals = np.random.exponential(0.1025, 6200)
timestamps = np.cumsum(inter_arrivals)
generate_transactions(timestamps, 'high')

# OVERLOAD: untuk 100% utilization
inter_arrivals = np.random.exponential(0.0825, 8280)
timestamps = np.cumsum(inter_arrivals)
generate_transactions(timestamps, 'overload')

# SERVER DOWN: Realistic scenario - high traffic dengan kondisi normal tapi akan mengalami downtime
# Data yang sama dengan high traffic karena downtime ditangani oleh sistem
inter_arrivals = np.random.exponential(0.1025, 6200)
timestamps = np.cumsum(inter_arrivals)
generate_transactions(timestamps, 'server_down')

# MIXED: 90% utilization - banyak transaksi dengan amount beragam (kecil-besar)
inter_arrivals = np.random.exponential(0.098, 6650)  # untuk 90% utilization
timestamps = np.cumsum(inter_arrivals)
generate_transactions(timestamps, 'mixed')

print("\n✓ Dataset dengan volume lebih besar sudah dibuat!")
