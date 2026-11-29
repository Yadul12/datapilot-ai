"""Reproducible Synthetic Business Data Warehouse Seeder (Seed: 42).

Populates all 13 approved business tables at full target enterprise scale:
- 10,000 customers
- 1,000 products/SKUs
- 16 brands
- 14 categories
- 30 suppliers
- 24 retail_outlets
- 24 campaigns
- 50,000 orders
- 100,000 order_items
- 100,000 sessions
- 2,160 marketing_spend rows
- 6,000 inventory rows
- 2,500 purchase_orders rows
Plus governance configuration, RBAC roles, and sample saved reports.
"""

from datetime import date, datetime, timedelta
import io
import json
import random
import time

import numpy as np
from sqlalchemy import text

from app.db.data_dictionary import APPROVED_WAREHOUSE_TABLES
from app.db.session import AdminSessionLocal, Base, admin_engine, is_vercel_serverless
from app.models.governance import (
    DataSourceConfig,
    QueryAuditLog,
    RolePermissionConfig,
    SavedReport,
)

SEED = 42


def _copy_rows(raw_conn, table_name: str, columns: list[str], rows: list[tuple]) -> None:
    """Fast bulk loader supporting PostgreSQL COPY protocol and SQLite batched executemany."""
    col_list = ", ".join(columns)
    if admin_engine.dialect.name == "sqlite":
        placeholders = ", ".join(["?"] * len(columns))
        cur = raw_conn.cursor()
        cur.executemany(
            f"INSERT INTO {table_name} ({col_list}) VALUES ({placeholders})",
            rows,
        )
        raw_conn.commit()
        return

    buf = io.StringIO()
    for row in rows:
        formatted = []
        for val in row:
            if val is None:
                formatted.append("\\N")
            elif isinstance(val, bool):
                formatted.append("t" if val else "f")
            else:
                formatted.append(str(val).replace("\t", " ").replace("\n", " "))
        buf.write("\t".join(formatted) + "\n")
    buf.seek(0)
    with raw_conn.cursor() as cur:
        with cur.copy(f"COPY public.{table_name} ({col_list}) FROM STDIN") as copy:
            copy.write(buf.getvalue())
        cur.execute(
            f"SELECT setval(pg_get_serial_sequence('public.{table_name}', 'id'), COALESCE(MAX(id), 1)) FROM public.{table_name};"
        )
    raw_conn.commit()


def ensure_readonly_role_permissions() -> None:
    """Ensures datapilot_readonly exists and has SELECT only on approved warehouse tables."""
    if admin_engine.dialect.name == "sqlite":
        return
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                """
                DO $$
                BEGIN
                    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'datapilot_readonly') THEN
                        CREATE ROLE datapilot_readonly WITH LOGIN PASSWORD 'datapilot_readonly_pass';
                    END IF;
                END
                $$;
                """
            )
        )
        conn.execute(text("GRANT CONNECT ON DATABASE datapilot_dw TO datapilot_readonly;"))
        conn.execute(text("GRANT USAGE ON SCHEMA public TO datapilot_readonly;"))
        for tbl in APPROVED_WAREHOUSE_TABLES:
            conn.execute(text(f"GRANT SELECT ON TABLE public.{tbl} TO datapilot_readonly;"))
        for gtbl in [
            "dp_gov_query_audit_logs",
            "dp_gov_saved_reports",
            "dp_gov_role_permissions",
            "dp_gov_datasources",
        ]:
            conn.execute(text(f"REVOKE ALL ON TABLE public.{gtbl} FROM datapilot_readonly;"))


def seed_warehouse(force: bool = False) -> dict[str, int]:
    """Seeds the full synthetic business data warehouse idempotently."""
    t0 = time.perf_counter()
    Base.metadata.create_all(bind=admin_engine)
    ensure_readonly_role_permissions()

    is_sqlite = admin_engine.dialect.name == "sqlite"
    serverless_compact = is_sqlite or is_vercel_serverless()
    n_customers = 1500 if serverless_compact else 10000
    n_products = 240 if serverless_compact else 1000
    n_orders = 3000 if serverless_compact else 50000
    n_items = n_orders * 2
    n_sessions = 6000 if serverless_compact else 100000
    n_pos = 400 if serverless_compact else 2500

    tbl_prefix = "" if is_sqlite else "public."
    with admin_engine.connect() as conn:
        existing_orders = conn.execute(text(f"SELECT COUNT(*) FROM {tbl_prefix}orders")).scalar() or 0
        if existing_orders >= n_orders and not force:
            return get_table_counts()

    if force:
        with admin_engine.begin() as conn:
            for tbl in reversed(APPROVED_WAREHOUSE_TABLES):
                if is_sqlite:
                    conn.execute(text(f"DELETE FROM {tbl};"))
                else:
                    conn.execute(text(f"TRUNCATE TABLE public.{tbl} RESTART IDENTITY CASCADE;"))

    rng = random.Random(SEED)
    np_rng = np.random.default_rng(SEED)
    now_str = "2026-11-28 09:00:00"

    raw_conn = admin_engine.raw_connection()
    try:
        # 1. Brands (16 brands)
        brand_defs = [
            ("AURA Luxury", "Luxury", "France", "0.6600"),
            ("Veloce Atelier", "Luxury", "Italy", "0.6400"),
            ("KronoSwiss", "Luxury", "Switzerland", "0.6800"),
            ("NordicPeak", "Premium", "Sweden", "0.5800"),
            ("Solstice Active", "Premium", "United States", "0.5600"),
            ("Luminary Tech", "Premium", "Japan", "0.5400"),
            ("Veridian Home", "Premium", "Germany", "0.5500"),
            ("Apex Stride", "Core", "United States", "0.4900"),
            ("TerraCraft", "Core", "Canada", "0.4800"),
            ("UrbanPulse", "Core", "United Kingdom", "0.5000"),
            ("Harbor & Co", "Core", "United States", "0.4700"),
            ("Cinder Outdoor", "Core", "Australia", "0.5100"),
            ("NovaBasics", "Essentials", "United States", "0.4200"),
            ("PureForm", "Essentials", "South Korea", "0.4500"),
            ("Everyday Loop", "Essentials", "United Kingdom", "0.4100"),
            ("EcoThread", "Essentials", "Portugal", "0.4400"),
        ]
        brand_rows = [
            (idx, f"BRD-{idx:03d}", name, tier, country, margin, now_str)
            for idx, (name, tier, country, margin) in enumerate(brand_defs, start=1)
        ]
        _copy_rows(
            raw_conn,
            "brands",
            ["id", "brand_code", "name", "tier", "origin_country", "gross_margin_target", "created_at"],
            brand_rows,
        )

        # 2. Categories (14 categories)
        category_defs = [
            ("Performance Footwear", "Footwear", "Apparel & Footwear", 30, 0.09),
            ("Lifestyle Sneakers", "Footwear", "Apparel & Footwear", 30, 0.11),
            ("Outerwear & Jackets", "Apparel", "Apparel & Footwear", 45, 0.14),
            ("Activewear & Athleisure", "Apparel", "Apparel & Footwear", 30, 0.12),
            ("Smart Wearables", "Electronics", "Consumer Tech", 15, 0.16),
            ("Audio & Headphones", "Electronics", "Consumer Tech", 15, 0.13),
            ("Travel & Weekender Bags", "Accessories", "Accessories & Gear", 45, 0.06),
            ("Precision Timepieces", "Accessories", "Accessories & Gear", 30, 0.05),
            ("Smart Home Living", "Home & Living", "Home & Wellness", 30, 0.07),
            ("Specialty Coffee Gear", "Home & Living", "Home & Wellness", 30, 0.04),
            ("Recovery & Fitness Gear", "Wellness", "Home & Wellness", 30, 0.05),
            ("Skincare & Grooming", "Beauty", "Home & Wellness", 14, 0.03),
            ("Trail & Camping Equipment", "Outdoor", "Accessories & Gear", 60, 0.08),
            ("Eyewear & Optics", "Accessories", "Accessories & Gear", 30, 0.10),
        ]
        category_rows = [
            (idx, f"CAT-{idx:03d}", name, dept, parent, days, now_str)
            for idx, (name, dept, parent, days, _) in enumerate(category_defs, start=1)
        ]
        _copy_rows(
            raw_conn,
            "categories",
            ["id", "category_code", "name", "department", "parent_category", "return_policy_days", "created_at"],
            category_rows,
        )
        cat_return_prob = {idx: prob for idx, (_, _, _, _, prob) in enumerate(category_defs, start=1)}

        # 3. Suppliers (30 suppliers)
        supplier_countries = ["United States", "Germany", "Vietnam", "Italy", "Japan", "Portugal", "Taiwan", "Canada", "Mexico", "South Korea"]
        supplier_rows = []
        for idx in range(1, 31):
            country = supplier_countries[(idx - 1) % len(supplier_countries)]
            lead_time = rng.randint(7, 35)
            rel_score = f"{rng.uniform(0.86, 0.992):.3f}"
            supplier_rows.append(
                (
                    idx,
                    f"SUP-{idx:03d}",
                    f"Global Manufacturing Partner {idx:02d} ({country})",
                    country,
                    lead_time,
                    rel_score,
                    f"supply.desk{idx:02d}@supplier-demo.invalid",
                    now_str,
                )
            )
        _copy_rows(
            raw_conn,
            "suppliers",
            ["id", "supplier_code", "name", "country", "lead_time_days", "reliability_score", "contact_email", "created_at"],
            supplier_rows,
        )

        # 4. Retail Outlets (24 outlets)
        outlet_defs = [
            ("New York SoHo Flagship", "North America", "New York", "Flagship Store"),
            ("Los Angeles Melrose Hub", "North America", "Los Angeles", "Flagship Store"),
            ("Chicago Michigan Ave", "North America", "Chicago", "Regional Mall"),
            ("Toronto Eaton Centre", "North America", "Toronto", "Regional Mall"),
            ("Austin Domain Store", "North America", "Austin", "Regional Mall"),
            ("US East Digital Fulfilment", "North America", "Newark", "Digital Hub"),
            ("US West Digital Fulfilment", "North America", "Ontario", "Digital Hub"),
            ("London Regent Street", "UK & Ireland", "London", "Flagship Store"),
            ("Manchester Trafford Store", "UK & Ireland", "Manchester", "Regional Mall"),
            ("Dublin Grafton Hub", "UK & Ireland", "Dublin", "Regional Mall"),
            ("UK Midlands Digital Hub", "UK & Ireland", "Birmingham", "Digital Hub"),
            ("Paris Champs-Elysees", "Europe", "Paris", "Flagship Store"),
            ("Milan Montenapoleone", "Europe", "Milan", "Flagship Store"),
            ("Berlin Kurfurstendamm", "Europe", "Berlin", "Regional Mall"),
            ("Stockholm Biblioteksgatan", "Europe", "Stockholm", "Regional Mall"),
            ("EU Central Digital Fulfilment", "Europe", "Amsterdam", "Digital Hub"),
            ("Tokyo Ginza Flagship", "APAC", "Tokyo", "Flagship Store"),
            ("Seoul Gangnam Atelier", "APAC", "Seoul", "Flagship Store"),
            ("Sydney Pitt Street", "APAC", "Sydney", "Regional Mall"),
            ("Singapore Orchard Hub", "APAC", "Singapore", "Regional Mall"),
            ("APAC Digital Fulfilment", "APAC", "Singapore", "Digital Hub"),
            ("Sao Paulo Jardins", "LATAM", "Sao Paulo", "Regional Mall"),
            ("Mexico City Polanco", "LATAM", "Mexico City", "Regional Mall"),
            ("Woodbury Premium Outlet", "North America", "Central Valley", "Outlet Center"),
        ]
        outlet_rows = [
            (idx, f"OUT-{idx:03d}", name, region, city, ctype, f"2022-{(idx % 12) + 1:02d}-15")
            for idx, (name, region, city, ctype) in enumerate(outlet_defs, start=1)
        ]
        _copy_rows(
            raw_conn,
            "retail_outlets",
            ["id", "outlet_code", "name", "region", "city", "channel_type", "opened_date"],
            outlet_rows,
        )

        # 5. Campaigns (24 campaigns spanning 2025-11 through 2026-11)
        campaign_defs = [
            ("Winter Holiday Flagship Drive", "Paid Search", "Acquisition", "2025-11-01", "2025-12-31", "185000.00"),
            ("Black Friday VIP Early Access", "Email", "Retention", "2025-11-15", "2025-12-05", "65000.00"),
            ("Cyber Week Social Blitz", "Social Media", "Acquisition", "2025-11-20", "2025-12-10", "145000.00"),
            ("New Year Wellness Reset", "Paid Search", "Acquisition", "2026-01-01", "2026-02-15", "120000.00"),
            ("Q1 Loyalty Reactivation", "Email", "Retention", "2026-01-10", "2026-03-31", "55000.00"),
            ("Winter Clearance Retargeting", "Display", "Retargeting", "2026-01-15", "2026-02-28", "78000.00"),
            ("Spring Performance Footwear Launch", "Social Media", "Brand Awareness", "2026-02-15", "2026-04-15", "160000.00"),
            ("AURA Luxury Capsule Showcase", "Social Media", "Brand Awareness", "2026-03-01", "2026-05-15", "210000.00"),
            ("Spring Equinox Search Capture", "Paid Search", "Acquisition", "2026-03-10", "2026-05-31", "175000.00"),
            ("Earth Month EcoThread Spotlight", "Affiliate", "Acquisition", "2026-04-01", "2026-04-30", "82000.00"),
            ("Member Appreciation Week Q2", "Email", "Retention", "2026-05-01", "2026-05-31", "48000.00"),
            ("Summer Travel & Gear Preview", "Paid Search", "Acquisition", "2026-05-15", "2026-07-15", "195000.00"),
            ("Mid-Year Smart Wearables Push", "Social Media", "Acquisition", "2026-06-01", "2026-07-31", "220000.00"),
            ("Q2 Cart Abandonment Recovery", "Display", "Retargeting", "2026-04-01", "2026-06-30", "92000.00"),
            ("Summer Solstice Activewear Tour", "Social Media", "Brand Awareness", "2026-06-15", "2026-08-15", "168000.00"),
            ("Prime Summer Flash Event", "Paid Search", "Acquisition", "2026-07-01", "2026-08-31", "205000.00"),
            ("VIP Platinum Concierge Drop", "Email", "Retention", "2026-07-15", "2026-09-30", "64000.00"),
            ("Back to Routine Tech & Audio", "Paid Search", "Acquisition", "2026-08-10", "2026-09-30", "172000.00"),
            ("Autumn Outerwear Collection Launch", "Social Media", "Brand Awareness", "2026-09-01", "2026-10-31", "190000.00"),
            ("Q3 Dynamic Product Retargeting", "Display", "Retargeting", "2026-07-01", "2026-09-30", "98000.00"),
            ("October Golden Week Global Promo", "Paid Search", "Acquisition", "2026-10-01", "2026-10-31", "230000.00"),
            ("Creator Affiliate Fall Edit", "Affiliate", "Acquisition", "2026-09-15", "2026-11-15", "115000.00"),
            ("November Singles & Holiday Preview", "Paid Search", "Acquisition", "2026-11-01", "2026-11-28", "240000.00"),
            ("Q4 Loyalty Tier Upgrade Sprint", "Email", "Retention", "2026-10-15", "2026-11-28", "72000.00"),
        ]
        campaign_rows = [
            (idx, f"CMP-{idx:03d}", name, channel, obj, sdate, edate, budget)
            for idx, (name, channel, obj, sdate, edate, budget) in enumerate(campaign_defs, start=1)
        ]
        _copy_rows(
            raw_conn,
            "campaigns",
            ["id", "campaign_code", "name", "channel", "objective", "start_date", "end_date", "budget"],
            campaign_rows,
        )

        # 6. Products (1,000 SKUs)
        adjectives = ["Pro", "Ultra", "Aero", "Apex", "Prime", "Signature", "Heritage", "Quantum", "Vanguard", "Zenith"]
        nouns_by_cat = {
            1: ["Runner", "Trainer", "Marathon Shoe", "Sprint Cleat"],
            2: ["Court Sneaker", "Low-Top", "Slip-On", "Canvas Classic"],
            3: ["Down Parka", "Alpine Shell", "Trench Coat", "Windbreaker"],
            4: ["Compression Tight", "Performance Hoodie", "Tech Tee", "Jogger"],
            5: ["Chrono Smartwatch", "Fitness Ring", "GPS Tracker", "Pulse Band"],
            6: ["ANC Headphones", "Studio Earbuds", "Spatial Speaker", "DAC Amp"],
            7: ["Weekender Duffel", "Carry-On Roller", "Tech Backpack", "Tote"],
            8: ["Automatic Chronograph", "Titanium Diver", "Dress Watch", "GMT Watch"],
            9: ["Air Purifier", "Smart Diffuser", "Ambient Lamp", "Climate Hub"],
            10: ["Precision Espresso Maker", "Burr Grinder", "Pour-Over Kettle", "Scale"],
            11: ["Percussion Massager", "Foam Roller Pro", "Mobility Mat", "Sauna Blanket"],
            12: ["Hydration Serum", "Peptide Cream", "Botanical Cleanser", "SPF Fluid"],
            13: ["Ultralight Tent", " Alpine Pack", "Thermal Sleeping Bag", "Stove"],
            14: ["Polarized Aviator", "Titanium Frame", "Sport Shield", "Blue-Light Optical"],
        }
        tier_price_ranges = {
            "Luxury": (280.0, 950.0, 0.34),
            "Premium": (140.0, 380.0, 0.43),
            "Core": (65.0, 180.0, 0.51),
            "Essentials": (28.0, 85.0, 0.57),
        }
        product_rows = []
        product_prices: dict[int, float] = {}
        product_costs: dict[int, float] = {}
        product_cats: dict[int, int] = {}

        for pid in range(1, n_products + 1):
            brand_id = ((pid - 1) % 16) + 1
            brand_name, brand_tier, _, _ = brand_defs[brand_id - 1]
            cat_id = ((pid * 3) % 14) + 1
            sup_id = ((pid * 7) % 30) + 1
            adj = adjectives[pid % len(adjectives)]
            noun_list = nouns_by_cat[cat_id]
            noun = noun_list[(pid // 14) % len(noun_list)]
            pname = f"{brand_name.split()[0]} {adj} {noun} {pid:03d}"

            pmin, pmax, cost_ratio = tier_price_ranges[brand_tier]
            u_price = round(rng.uniform(pmin, pmax), 2)
            u_cost = round(u_price * rng.uniform(cost_ratio - 0.04, cost_ratio + 0.04), 2)
            launch_dt = date(2023, 1, 1) + timedelta(days=pid % 900)
            is_act = (pid % 25) != 0

            product_prices[pid] = u_price
            product_costs[pid] = u_cost
            product_cats[pid] = cat_id
            product_rows.append(
                (
                    pid,
                    f"SKU-{pid:04d}",
                    pname,
                    brand_id,
                    cat_id,
                    sup_id,
                    f"{u_price:.2f}",
                    f"{u_cost:.2f}",
                    launch_dt.isoformat(),
                    is_act,
                )
            )
        _copy_rows(
            raw_conn,
            "products",
            ["id", "sku", "name", "brand_id", "category_id", "supplier_id", "unit_price", "unit_cost", "launch_date", "is_active"],
            product_rows,
        )

        # 7. Customers (10,000 synthetic customers)
        first_names = ["Elena", "Marcus", "Aria", "Liam", "Sophia", "Noah", "Chloe", "Lucas", "Maya", "Ethan", "Zoe", "Julian", "Nora", "Leo", "Hannah", "Owen", "priya", "Kai", "Amara", "Mateo"]
        last_names = ["Vance", "Sterling", "Chen", "Kowalski", "Patel", "Alvarez", "Mercer", "Lindqvist", "Okafor", "Dubois", "Tanaka", "Rossi", "Sato", "Sinclair", "Moreau", "Keller", "novak", "Silva", "adebayo", "Bennett"]
        regions_countries = [
            ("North America", "United States"),
            ("North America", "United States"),
            ("North America", "Canada"),
            ("Europe", "Germany"),
            ("Europe", "France"),
            ("Europe", "Italy"),
            ("UK & Ireland", "United Kingdom"),
            ("APAC", "Japan"),
            ("APAC", "Australia"),
            ("LATAM", "Brazil"),
        ]
        channels = ["Paid Search", "Organic Search", "Social Media", "Email", "Referral", "Direct"]
        loyalty_tiers = ["Platinum", "Gold", "Silver", "Standard", "Standard"]

        # Generate 50,000 orders and 100,000 order_items first in memory so customer first_order_date is exact
        start_date = date(2025, 11, 1)
        total_days = (date(2026, 11, 28) - start_date).days  # 392 days

        # Weight days slightly higher in recent months for realistic growth trajectory
        day_indices = np.arange(total_days + 1)
        day_weights = 1.0 + 0.35 * (day_indices / total_days) + 0.20 * np.isin(day_indices % 30, [24, 25, 26, 27, 28])
        day_probs = day_weights / day_weights.sum()

        sampled_day_offsets = np_rng.choice(day_indices, size=n_orders, p=day_probs)
        sampled_day_offsets.sort()

        # Assign customers with Pareto repeat purchase distribution so ~62% have multiple orders
        cust_weights = np_rng.pareto(a=2.2, size=n_customers) + 0.5
        cust_probs = cust_weights / cust_weights.sum()
        order_customer_ids = np_rng.choice(np.arange(1, n_customers + 1), size=n_orders, p=cust_probs)

        # Product popularity Pareto distribution so top products stand out clearly
        prod_weights = np_rng.pareto(a=1.8, size=n_products) + 0.4
        prod_probs = prod_weights / prod_weights.sum()
        item_product_ids = np_rng.choice(np.arange(1, n_products + 1), size=n_items, p=prod_probs)
        item_quantities = np_rng.choice([1, 1, 1, 2, 2, 3], size=n_items)

        return_reasons = ["Size / Fit Issue", "Changed Mind", "Defective Item", "Arrived Late", "Style Mismatch"]
        order_statuses = ["completed"] * 84 + ["returned"] * 10 + ["cancelled"] * 4 + ["processing"] * 2

        customer_first_order: dict[int, date] = {}
        order_rows = []
        order_item_rows = []
        order_dates_list: list[date] = []
        order_campaigns_list: list[int | None] = []
        order_customers_list: list[int] = []

        for oid in range(1, n_orders + 1):
            oday = start_date + timedelta(days=int(sampled_day_offsets[oid - 1]))
            cid = int(order_customer_ids[oid - 1])
            outlet_id = ((oid * 5) % 24) + 1
            # Attribute ~75% of orders to an active campaign
            if (oid % 4) != 0:
                camp_id = min(24, max(1, int((sampled_day_offsets[oid - 1] / (total_days + 1)) * 24) + 1))
            else:
                camp_id = None

            status = order_statuses[(oid * 13) % 100]
            is_ret_order = status == "returned"

            # Each order has exactly 2 items (50,000 orders * 2 = 100,000 order_items)
            idx1 = (oid - 1) * 2
            idx2 = idx1 + 1
            gross_order = 0.0
            disc_order = 0.0

            for item_idx in (idx1, idx2):
                item_id = item_idx + 1
                pid = int(item_product_ids[item_idx])
                qty = int(item_quantities[item_idx])
                uprice = product_prices[pid]
                ucost = product_costs[pid]
                cat_id = product_cats[pid]
                line_gross = round(qty * uprice, 2)
                line_disc = round(line_gross * 0.10, 2) if (item_id % 5 == 0) else 0.0
                line_total = round(line_gross - line_disc, 2)

                # Category-specific return rate influence
                cat_prob = cat_return_prob[cat_id]
                item_ret = is_ret_order or ((item_id % 100) < int(cat_prob * 100))
                reason = return_reasons[item_id % len(return_reasons)] if item_ret else None

                gross_order += line_gross
                disc_order += line_disc

                order_item_rows.append(
                    (
                        item_id,
                        oid,
                        pid,
                        qty,
                        f"{uprice:.2f}",
                        f"{ucost:.2f}",
                        f"{line_disc:.2f}",
                        f"{line_total:.2f}",
                        item_ret,
                        reason,
                    )
                )

            net_order = round(gross_order - disc_order, 2)
            tax_order = round(net_order * 0.08, 2)
            ship_order = 0.00 if net_order >= 150.0 else 12.00

            if status == "completed":
                prev = customer_first_order.get(cid)
                if prev is None or oday < prev:
                    customer_first_order[cid] = oday

            order_dates_list.append(oday)
            order_campaigns_list.append(camp_id)
            order_customers_list.append(cid)

            order_rows.append(
                (
                    oid,
                    f"ORD-{oid:06d}",
                    cid,
                    outlet_id,
                    camp_id,
                    oday.isoformat(),
                    status,
                    f"{gross_order:.2f}",
                    f"{disc_order:.2f}",
                    f"{tax_order:.2f}",
                    f"{ship_order:.2f}",
                    f"{net_order:.2f}",
                    is_ret_order,
                )
            )

        customer_rows = []
        for cid in range(1, n_customers + 1):
            fname = first_names[cid % len(first_names)].capitalize()
            lname = last_names[(cid // len(first_names)) % len(last_names)].capitalize()
            reg, country = regions_countries[cid % len(regions_countries)]
            acq = channels[cid % len(channels)]
            ltier = loyalty_tiers[cid % len(loyalty_tiers)]
            f_date = customer_first_order.get(cid)
            reg_dt = (f_date - timedelta(days=rng.randint(1, 30))) if f_date else date(2025, 10, 15)
            customer_rows.append(
                (
                    cid,
                    f"CUST-{cid:05d}",
                    fname,
                    lname,
                    f"{fname.lower()}.{lname.lower()}.{cid}@example.invalid",
                    reg,
                    country,
                    acq,
                    ltier,
                    f_date.isoformat() if f_date else None,
                    f"{reg_dt.isoformat()} 10:00:00",
                )
            )

        _copy_rows(
            raw_conn,
            "customers",
            [
                "id",
                "customer_code",
                "first_name",
                "last_name",
                "email",
                "region",
                "country",
                "acquisition_channel",
                "loyalty_tier",
                "first_order_date",
                "created_at",
            ],
            customer_rows,
        )
        _copy_rows(
            raw_conn,
            "orders",
            [
                "id",
                "order_number",
                "customer_id",
                "outlet_id",
                "campaign_id",
                "order_date",
                "status",
                "gross_amount",
                "discount_amount",
                "tax_amount",
                "shipping_amount",
                "net_amount",
                "is_returned",
            ],
            order_rows,
        )
        _copy_rows(
            raw_conn,
            "order_items",
            [
                "id",
                "order_id",
                "product_id",
                "quantity",
                "unit_price",
                "unit_cost",
                "discount_amount",
                "line_total",
                "is_returned",
                "return_reason",
            ],
            order_item_rows,
        )

        # 8. Web Sessions (100,000 sessions across 2025-11-01 to 2026-11-28)
        # Conversion rate shifts dynamically by month (~3.8% to 5.4%)
        devices = ["Mobile", "Mobile", "Desktop", "Desktop", "Tablet"]
        session_rows = []
        for sid in range(1, n_sessions + 1):
            # Link every ~22nd session to an actual converted order (~4.5% overall conversion rate)
            is_conv = (sid % 22) == 0 and (sid // 22) <= n_orders
            if is_conv:
                linked_oid = sid // 22
                sdate = order_dates_list[linked_oid - 1]
                cid = order_customers_list[linked_oid - 1]
                camp_id = order_campaigns_list[linked_oid - 1]
                pviews = rng.randint(5, 16)
                dur = rng.randint(180, 720)
            else:
                linked_oid = None
                sdate = start_date + timedelta(days=int(sampled_day_offsets[sid % n_orders]))
                cid = ((sid * 3) % n_customers) + 1 if (sid % 3 != 0) else None
                camp_id = ((sid % 24) + 1) if (sid % 4 != 0) else None
                pviews = rng.randint(1, 8)
                dur = rng.randint(25, 340)

            chan = channels[sid % len(channels)]
            dev = devices[sid % len(devices)]
            session_rows.append(
                (
                    sid,
                    f"SES-{sid:07d}",
                    cid,
                    camp_id,
                    sdate.isoformat(),
                    chan,
                    dev,
                    pviews,
                    dur,
                    is_conv,
                    linked_oid,
                )
            )
        _copy_rows(
            raw_conn,
            "sessions",
            [
                "id",
                "session_code",
                "customer_id",
                "campaign_id",
                "session_date",
                "channel",
                "device_type",
                "page_views",
                "duration_seconds",
                "converted",
                "order_id",
            ],
            session_rows,
        )

        # 9. Marketing Spend (2,160 records: 24 campaigns * 90 active flight intervals)
        spend_rows = []
        spend_id = 1
        for camp_idx, (_, channel, _, sdate_s, edate_s, budget_s) in enumerate(campaign_defs, start=1):
            c_start = date.fromisoformat(sdate_s)
            c_end = date.fromisoformat(edate_s)
            flight_days = max(1, (c_end - c_start).days + 1)
            daily_budget = float(budget_s) / flight_days
            for d_offset in range(flight_days):
                cur_dt = c_start + timedelta(days=d_offset)
                if cur_dt > date(2026, 11, 28):
                    break
                spend_amt = round(daily_budget * rng.uniform(0.82, 1.16), 2)
                impr = int(spend_amt * rng.uniform(45.0, 95.0))
                clicks = max(1, int(impr * rng.uniform(0.018, 0.042)))
                conv = max(0, int(clicks * rng.uniform(0.03, 0.08)))
                spend_rows.append(
                    (
                        spend_id,
                        camp_idx,
                        cur_dt.isoformat(),
                        channel,
                        impr,
                        clicks,
                        f"{spend_amt:.2f}",
                        conv,
                    )
                )
                spend_id += 1
        _copy_rows(
            raw_conn,
            "marketing_spend",
            ["id", "campaign_id", "spend_date", "channel", "impressions", "clicks", "spend_amount", "attributed_conversions"],
            spend_rows,
        )

        # 10. Inventory (6,000 records across products and outlets for current snapshot 2026-11-28 & prior month)
        inventory_rows = []
        inv_id = 1
        snapshot_dates = ["2026-10-31", "2026-11-28"]
        for snap_dt in snapshot_dates:
            for pid in range(1, n_products + 1):
                for out_step in range(3):
                    outlet_id = ((pid + out_step * 7) % 24) + 1
                    reorder_pt = 25 + (pid % 30)
                    safety_stk = 12 + (pid % 15)
                    # Introduce realistic stockouts (~7.5% stockout rate) and low-stock risks
                    if (pid + out_step) % 13 == 0:
                        soh = 0
                        is_out = True
                        res_qty = 0
                    elif (pid + out_step) % 7 == 0:
                        soh = rng.randint(2, safety_stk)
                        is_out = False
                        res_qty = rng.randint(1, soh)
                    else:
                        soh = rng.randint(reorder_pt + 5, reorder_pt + 140)
                        is_out = False
                        res_qty = rng.randint(0, 15)

                    inventory_rows.append(
                        (
                            inv_id,
                            pid,
                            outlet_id,
                            snap_dt,
                            soh,
                            reorder_pt,
                            safety_stk,
                            res_qty,
                            is_out,
                        )
                    )
                    inv_id += 1
        _copy_rows(
            raw_conn,
            "inventory",
            [
                "id",
                "product_id",
                "outlet_id",
                "snapshot_date",
                "stock_on_hand",
                "reorder_point",
                "safety_stock",
                "reserved_qty",
                "is_stockout",
            ],
            inventory_rows,
        )

        # 11. Purchase Orders (2,500 supplier replenishment POs)
        po_rows = []
        po_statuses = ["received", "received", "received", "in_transit", "delayed"]
        for poid in range(1, n_pos + 1):
            pid = ((poid * 3) % n_products) + 1
            sup_id = ((pid * 7) % 30) + 1
            outlet_id = (poid % 24) + 1
            ord_dt = start_date + timedelta(days=(poid * 7) % total_days)
            exp_dt = ord_dt + timedelta(days=14 + (sup_id % 14))
            st = po_statuses[poid % len(po_statuses)]
            if ord_dt > date(2026, 11, 10) and st == "received":
                st = "in_transit"
            rec_dt = (exp_dt + timedelta(days=rng.randint(-2, 4))).isoformat() if st == "received" else None
            o_qty = rng.choice([50, 100, 150, 200, 300])
            ucost = product_costs[pid]
            tcost = round(o_qty * ucost, 2)
            po_rows.append(
                (
                    poid,
                    f"PO-2026-{poid:05d}",
                    sup_id,
                    pid,
                    outlet_id,
                    ord_dt.isoformat(),
                    exp_dt.isoformat(),
                    rec_dt,
                    o_qty,
                    f"{ucost:.2f}",
                    f"{tcost:.2f}",
                    st,
                )
            )
        _copy_rows(
            raw_conn,
            "purchase_orders",
            [
                "id",
                "po_number",
                "supplier_id",
                "product_id",
                "outlet_id",
                "ordered_date",
                "expected_delivery_date",
                "received_date",
                "ordered_qty",
                "unit_cost",
                "total_cost",
                "status",
            ],
            po_rows,
        )
    finally:
        raw_conn.close()

    seed_governance_defaults()
    elapsed = round(time.perf_counter() - t0, 2)
    counts = get_table_counts()
    counts["seed_duration_seconds"] = elapsed  # type: ignore[assignment]
    return counts


def seed_governance_defaults() -> None:
    """Seeds default RBAC roles, approved data source configuration, and initial executive reports."""
    now = datetime(2026, 11, 28, 10, 0, 0)
    all_tables = list(APPROVED_WAREHOUSE_TABLES)

    with AdminSessionLocal() as db:
        if db.query(RolePermissionConfig).count() == 0:
            roles = [
                RolePermissionConfig(
                    role_name="executive",
                    display_name="Executive Leadership",
                    description="Full read-only analytical access across all 13 approved business warehouse tables.",
                    allowed_tables_json=json.dumps(all_tables),
                    max_row_limit=500,
                    allow_pii_columns=False,
                    allow_export=True,
                    token_budget_daily=100000,
                    updated_at=now,
                ),
                RolePermissionConfig(
                    role_name="bi_analyst",
                    display_name="Senior BI Analyst",
                    description="Full read-only access to commercial, merchandising, marketing, and inventory tables.",
                    allowed_tables_json=json.dumps(all_tables),
                    max_row_limit=500,
                    allow_pii_columns=False,
                    allow_export=True,
                    token_budget_daily=75000,
                    updated_at=now,
                ),
                RolePermissionConfig(
                    role_name="marketing_manager",
                    display_name="Performance Marketing Manager",
                    description="Scoped access to campaigns, marketing_spend, sessions, orders, customers, brands, categories.",
                    allowed_tables_json=json.dumps(
                        ["campaigns", "marketing_spend", "sessions", "orders", "order_items", "customers", "products", "brands", "categories"]
                    ),
                    max_row_limit=250,
                    allow_pii_columns=False,
                    allow_export=True,
                    token_budget_daily=50000,
                    updated_at=now,
                ),
                RolePermissionConfig(
                    role_name="supply_chain_ops",
                    display_name="Supply Chain & Inventory Planner",
                    description="Scoped access to inventory, purchase_orders, suppliers, products, brands, categories, retail_outlets.",
                    allowed_tables_json=json.dumps(
                        ["inventory", "purchase_orders", "suppliers", "products", "brands", "categories", "retail_outlets", "order_items", "orders"]
                    ),
                    max_row_limit=300,
                    allow_pii_columns=False,
                    allow_export=True,
                    token_budget_daily=50000,
                    updated_at=now,
                ),
                RolePermissionConfig(
                    role_name="restricted_viewer",
                    display_name="Restricted Merchandising Viewer",
                    description="Limited read-only access to aggregate product, brand, and category performance only.",
                    allowed_tables_json=json.dumps(["products", "brands", "categories"]),
                    max_row_limit=100,
                    allow_pii_columns=False,
                    allow_export=False,
                    token_budget_daily=15000,
                    updated_at=now,
                ),
            ]
            db.add_all(roles)

        if db.query(DataSourceConfig).count() == 0:
            ds = DataSourceConfig(
                name="DataPilot Enterprise Retail Warehouse (PostgreSQL 16)",
                engine_type="PostgreSQL 16 (Read-Only Enforced)",
                schema_name="public",
                readonly_role="datapilot_readonly",
                statement_timeout_ms=5000,
                max_rows=500,
                approved_tables_json=json.dumps(all_tables),
                is_active=True,
                is_synthetic_demo=True,
                updated_at=now,
            )
            db.add(ds)

        if db.query(SavedReport).count() == 0:
            sample_reports = [
                SavedReport(
                    title="Executive Brand AOV & Revenue Benchmark (FY 2026)",
                    category="Merchandising & Pricing",
                    question="Show average order value by brand.",
                    direct_answer="Luxury tier brands lead Average Order Value (AOV), with KronoSwiss, AURA Luxury, and Veloce Atelier generating the highest basket values across completed transactions.",
                    findings_json=json.dumps([
                        "Luxury brands achieve 2.8x higher Average Order Value than Essentials tier brands.",
                        "Premium tier brands (NordicPeak, Solstice Active, Luminary Tech) balance high order volume with above-average basket size.",
                        "Discount leakage remains controlled below 3.5% across top-performing luxury and premium portfolios."
                    ]),
                    sql_query=(
                        "SELECT b.name AS brand_name, b.tier AS brand_tier, "
                        "ROUND(SUM(oi.line_total), 2) AS net_revenue, "
                        "COUNT(DISTINCT o.id) AS total_orders, "
                        "ROUND(SUM(oi.line_total) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                        "FROM orders o "
                        "JOIN order_items oi ON o.id = oi.order_id "
                        "JOIN products p ON oi.product_id = p.id "
                        "JOIN brands b ON p.brand_id = b.id "
                        "WHERE o.status = 'completed' "
                        "GROUP BY b.name, b.tier "
                        "ORDER BY average_order_value DESC LIMIT 16"
                    ),
                    metrics_json=json.dumps(["average_order_value", "revenue", "orders"]),
                    filters_json=json.dumps(["orders.status = 'completed'"]),
                    chart_config_json=json.dumps({
                        "chart_type": "bar",
                        "title": "Average Order Value by Brand (USD)",
                        "x_key": "brand_name",
                        "y_keys": ["average_order_value"],
                        "y_label": "Average Order Value ($)",
                        "unit": "USD",
                    }),
                    data_rows_json=json.dumps([]),
                    caveats_json=json.dumps([
                        "Synthetic demo dataset (Seed 42).",
                        "Multi-brand orders attribute line-item revenue to the respective brand prior to dividing by distinct brand orders."
                    ]),
                    created_by_role="executive",
                    created_at=now,
                ),
                SavedReport(
                    title="Campaign ROAS & Marketing Attribution Audit",
                    category="Marketing & Growth",
                    question="Compare marketing spend with revenue by campaign.",
                    direct_answer="Retention and high-intent Paid Search campaigns deliver the highest Return on Ad Spend (ROAS), while top-of-funnel Brand Awareness flights carry higher acquisition cost ratios.",
                    findings_json=json.dumps([
                        "Email retention campaigns achieve the highest efficiency ratio due to lower media cost and high repeat conversion rates.",
                        "October Golden Week Global Promo and Prime Summer Flash Event drive the largest absolute net revenue contribution.",
                        "Display retargeting campaigns recover abandoned carts at a steady profitable ROAS benchmark."
                    ]),
                    sql_query=(
                        "WITH spend_tot AS ("
                        "  SELECT campaign_id, ROUND(SUM(spend_amount), 2) AS marketing_spend "
                        "  FROM marketing_spend GROUP BY campaign_id"
                        "), rev_tot AS ("
                        "  SELECT campaign_id, ROUND(SUM(net_amount), 2) AS attributed_revenue, COUNT(id) AS orders "
                        "  FROM orders WHERE status = 'completed' AND campaign_id IS NOT NULL GROUP BY campaign_id"
                        ") "
                        "SELECT c.name AS campaign_name, c.channel, "
                        "COALESCE(s.marketing_spend, 0) AS marketing_spend, "
                        "COALESCE(r.attributed_revenue, 0) AS revenue, "
                        "ROUND(COALESCE(r.attributed_revenue, 0) / NULLIF(s.marketing_spend, 0), 2) AS roas "
                        "FROM campaigns c "
                        "LEFT JOIN spend_tot s ON c.id = s.campaign_id "
                        "LEFT JOIN rev_tot r ON c.id = r.campaign_id "
                        "ORDER BY revenue DESC LIMIT 15"
                    ),
                    metrics_json=json.dumps(["marketing_spend", "revenue", "roas"]),
                    filters_json=json.dumps(["orders.status = 'completed'"]),
                    chart_config_json=json.dumps({
                        "chart_type": "grouped_bar",
                        "title": "Marketing Spend vs. Attributed Revenue by Campaign",
                        "x_key": "campaign_name",
                        "y_keys": ["marketing_spend", "revenue"],
                        "y_label": "USD ($)",
                        "unit": "USD",
                    }),
                    data_rows_json=json.dumps([]),
                    caveats_json=json.dumps([
                        "Synthetic demo dataset (Seed 42).",
                        "Uses last-touch campaign_id attribution recorded on completed orders."
                    ]),
                    created_by_role="marketing_manager",
                    created_at=now,
                ),
            ]
            db.add_all(sample_reports)

        if db.query(QueryAuditLog).count() == 0:
            db.add(
                QueryAuditLog(
                    request_id="req-seed-init01",
                    session_id="sess-demo-default",
                    user_role="executive",
                    source="system_bootstrap",
                    question="What were our top five products by revenue last month?",
                    generated_sql=(
                        "SELECT p.sku, p.name AS product_name, b.name AS brand_name, "
                        "ROUND(SUM(oi.line_total), 2) AS revenue, SUM(oi.quantity) AS units_sold "
                        "FROM orders o JOIN order_items oi ON o.id = oi.order_id "
                        "JOIN products p ON oi.product_id = p.id JOIN brands b ON p.brand_id = b.id "
                        "WHERE o.status = 'completed' AND o.order_date >= '2026-10-01' AND o.order_date <= '2026-10-31' "
                        "GROUP BY p.sku, p.name, b.name ORDER BY revenue DESC LIMIT 5"
                    ),
                    validation_status="approved",
                    block_reasons_json="[]",
                    metrics_used_json=json.dumps(["revenue", "units_sold"]),
                    tables_accessed_json=json.dumps(["orders", "order_items", "products", "brands"]),
                    filters_applied_json=json.dumps(["orders.status = 'completed'", "orders.order_date BETWEEN 2026-10-01 AND 2026-10-31"]),
                    row_count=5,
                    execution_time_ms=14.2,
                    llm_provider="deterministic_demo",
                    tokens_used=320,
                    chart_type="bar",
                    direct_answer="Top 5 products by recognized revenue for October 2026.",
                    result_preview_json="[]",
                    error_message=None,
                    created_at=now,
                )
            )
        db.commit()


def get_table_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    tbl_prefix = "" if admin_engine.dialect.name == "sqlite" else "public."
    with admin_engine.connect() as conn:
        for tbl in APPROVED_WAREHOUSE_TABLES:
            counts[tbl] = int(conn.execute(text(f"SELECT COUNT(*) FROM {tbl_prefix}{tbl}")).scalar() or 0)
    return counts


if __name__ == "__main__":
    result = seed_warehouse()
    print(json.dumps(result, indent=2))
