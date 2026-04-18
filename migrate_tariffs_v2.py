from sqlalchemy import create_engine, text

DATABASE_URL = 'postgresql://rentec:rentec123@localhost:5433/rentec_hes'

def migrate_tariffs_v2():
    print("[*] Adding Prime, Habitat and Tax columns to tariffs table...")
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE tariffs ADD COLUMN IF NOT EXISTS prime_charge FLOAT DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE tariffs ADD COLUMN IF NOT EXISTS habitat_charge FLOAT DEFAULT 0.0"))
            conn.execute(text("ALTER TABLE tariffs ADD COLUMN IF NOT EXISTS tva_rate FLOAT DEFAULT 0.19"))
            conn.execute(text("ALTER TABLE tariffs ADD COLUMN IF NOT EXISTS tva_exemption_kwh FLOAT DEFAULT 150.0"))
            conn.execute(text("ALTER TABLE tariffs ADD COLUMN IF NOT EXISTS ortn_rate FLOAT DEFAULT 3.0"))
            conn.execute(text("ALTER TABLE tariffs ADD COLUMN IF NOT EXISTS kwh_tax FLOAT DEFAULT 2.0"))
            conn.commit()
            print("[+] Migration SUCCESS: Tariff taxes ready.")
    except Exception as e:
        print(f"[!] Migration FAILED: {e}")

if __name__ == "__main__":
    migrate_tariffs_v2()
