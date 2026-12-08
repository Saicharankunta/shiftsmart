-- Pronto Ops Copilot: simulated operations database (SQLite)
-- Every table and column has a comment line so the SQL agent can ground its queries.

-- zones: one row per micro-market served from a single hub
CREATE TABLE zones (
    zone_id     INTEGER PRIMARY KEY,   -- 1..10
    zone_name   TEXT NOT NULL,         -- e.g. 'HSR Layout'
    hub_lat     REAL,                  -- hub latitude
    hub_lon     REAL,                  -- hub longitude
    city        TEXT                   -- always 'Bengaluru' in this dataset
);

-- customers: households that signed up
CREATE TABLE customers (
    customer_id         INTEGER PRIMARY KEY,
    zone_id             INTEGER REFERENCES zones(zone_id),
    signup_date         TEXT,          -- YYYY-MM-DD
    acquisition_channel TEXT           -- Referral | Instagram | Google | Society WhatsApp | Offline flyer
);

-- workers: house-help professionals ("pros"), each attached to one zone hub
CREATE TABLE workers (
    worker_id   INTEGER PRIMARY KEY,
    zone_id     INTEGER REFERENCES zones(zone_id),
    join_date   TEXT,                  -- YYYY-MM-DD
    training_score REAL                -- 4.2..4.9 onboarding assessment
);

-- bookings: one row per instant booking request
CREATE TABLE bookings (
    booking_id      INTEGER PRIMARY KEY,
    customer_id     INTEGER REFERENCES customers(customer_id),
    zone_id         INTEGER REFERENCES zones(zone_id),
    created_at      TEXT,              -- 'YYYY-MM-DD HH:MM' local time of the request
    hour_of_day     INTEGER,           -- 0..23, hour of created_at
    service_type    TEXT,              -- Cleaning | Utensils | Laundry | Cooking prep
    status          TEXT,              -- completed | cancelled (customer cancelled after seeing ETA) | unfulfilled (no worker available)
    worker_id       INTEGER REFERENCES workers(worker_id),  -- NULL unless completed
    arrival_minutes REAL,              -- minutes from request to worker arrival; NULL if unfulfilled. SLA = arrival_minutes <= 10
    duration_minutes INTEGER,          -- service length
    price_rs        INTEGER,           -- revenue in rupees; 0 unless completed
    rating          INTEGER            -- 1..5 customer rating, NULL if not rated
);

-- shifts: one row per worker per day worked
CREATE TABLE shifts (
    shift_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    worker_id    INTEGER REFERENCES workers(worker_id),
    zone_id      INTEGER REFERENCES zones(zone_id),
    shift_date   TEXT,                 -- YYYY-MM-DD
    start_hour   INTEGER,              -- shift start, 24h clock
    end_hour     INTEGER,              -- shift end, 24h clock (8-hour shifts)
    busy_minutes REAL,                 -- minutes spent travelling to + serving bookings. utilisation = busy_minutes / ((end_hour-start_hour)*60)
    pay_rs       INTEGER               -- cost of the shift in rupees
);

CREATE INDEX idx_b_zone_time ON bookings(zone_id, created_at);
CREATE INDEX idx_b_customer ON bookings(customer_id);
CREATE INDEX idx_s_zone_date ON shifts(zone_id, shift_date);
