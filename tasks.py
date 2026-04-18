from celery_app import celery_app
import time
import random
from datetime import datetime
from influx_client import save_meter_reading_influx, save_transformer_reading_influx

# Simulation helpers (moved from app.py to be accessible by workers)
def simulate_dcu_poll_async(protocol, meter_count):
    # Time per meter: 0.1s GPRS, 0.5s RF, 1.2s PLC (simulated industrial-grade)
    delay_map = {'PLC': 1.2, 'RF': 0.5, 'GPRS': 0.1}
    t_per_meter = delay_map.get(protocol, 0.5)
    total_wait = min(t_per_meter * meter_count, 30) # Max 30s simulation
    time.sleep(total_wait)
    
    return {
        "status": "success",
        "total_meters": meter_count,
        "meters_ok": int(meter_count * 0.98), # 98% success rate
        "meters_fail": int(meter_count * 0.02),
        "total_time_s": total_wait,
        "avg_latency_ms": int(t_per_meter * 1000)
    }

def generate_instantaneous_reading_async(meter_number):
    import random
    return {
        "meter_number": meter_number,
        "timestamp": datetime.utcnow().isoformat(),
        "instantaneous": {
            "voltage_v": random.uniform(220, 240),
            "current_a": random.uniform(0.1, 15.0),
            "power_kw": random.uniform(0.022, 3.6),
            "pf": random.uniform(0.9, 1.0)
        }
    }

@celery_app.task(name='tasks.poll_dcu_task')
def poll_dcu_task(dcu_id, dcu_name, protocol, meter_numbers):
    print(f"[*] Starting async poll for DCU {dcu_name} ({len(meter_numbers)} meters)")
    
    result = simulate_dcu_poll_async(protocol, len(meter_numbers))
    
    total_kw = 0
    for m_num in meter_numbers:
        reading = generate_instantaneous_reading_async(m_num)
        save_meter_reading_influx(m_num, reading["instantaneous"])
        total_kw += reading["instantaneous"]["power_kw"]
    
    # Save transformer reading if applicable
    save_transformer_reading_influx(dcu_name, {
        "input_kwh": total_kw * random.uniform(1.05, 1.15),
        "load_kva": total_kw * 1.2
    })
    
    return {
        "dcu_id": dcu_id,
        "dcu_name": dcu_name,
        "protocol": protocol,
        "meters_ok": result["meters_ok"],
        "total_meters": result["total_meters"],
        "success_rate": round((result["meters_ok"]/result["total_meters"])*100, 1),
        "avg_latency_ms": result["avg_latency_ms"],
        "total_time_s": result["total_time_s"],
        "timestamp": datetime.utcnow().isoformat()
    }

@celery_app.task(name='tasks.generate_billing_task')
def generate_billing_task(customer_ids):
    # Simulated heavy billing job for large batches
    count = 0
    for cid in customer_ids:
        # Complex calculation simulation
        time.sleep(0.05) 
        count += 1
    return {"processed": count, "timestamp": datetime.utcnow().isoformat()}
