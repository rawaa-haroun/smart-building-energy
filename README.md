# EnerSight: Smart Building Energy Waste Detection

EnerSight is a Python desktop app that finds where buildings waste electricity and estimates how much money could be saved. It compares each meter's daily use with its own normal level, gives every reading a waste score from 0 to 100, and suggests what to change.

I built it as my individual mini project for a Business Programming course at Universiti Tenaga Nasional (UNITEN), where I study Information Systems (Business Analytics).

> **About the data:** all buildings, customers and readings are simulated. UEM Edgenta is the company used as the case study in the coursework. It was not a client, and this project is not affiliated with or endorsed by it.

![Home screen](screenshots/01-home.png)

## What it does

- **Tracks energy use** for several buildings, split into air-con, lighting and general meters, with separate readings for opening hours and after hours.
- **Detects waste** by scoring each daily reading as Normal, Watch or High waste, and warns the user when a new reading looks wasteful.
- **Shows the results** in dashboard charts: use by meter type, waste scores, daily trend, and actual against expected use for each building.
- **Recommends savings**, such as switching the air-con off 30 minutes before closing, with an estimated monthly saving in kWh and RM.
- **Creates reports** on screen, as a text file, or as a formatted Excel workbook with six sheets.
- **Separates users by role.** The administrator sees every building, and each customer sees only their own.

## Screenshots

**Dashboard charts**

![Dashboard charts](screenshots/02-charts.png)

**Actual against expected use for each building**

![Actual against expected use](screenshots/03-actual-vs-expected.png)

**A high-waste reading: 687.9 kWh used, 441.3 kWh expected, 39% of it after hours**

![Waste score on the Energy Records screen](screenshots/04-waste-score.png)

**Recommendations with estimated monthly savings**

![Recommendations](screenshots/05-recommendations.png)

**Energy performance report for one customer**

![Report](screenshots/06-report.png)

## How the waste score works

1. **Baseline:** the median daily use of the meter over its previous 14 readings. At least 5 earlier readings are needed. The median is used so that one unusual day does not distort the normal level.
2. **Spike score (0 to 50):** how far the day's use is above the baseline. Use that is 50% above it, or more, gets the full 50 points.
3. **After-hours score (0 to 50):** how far the after-hours share is above the allowed 10%. A share of 50% or more gets the full 50 points.
4. **Result:** the two scores are added together. Below 25 is Normal, 25 to 49 is Watch, and 50 or more is High waste.

The administrator can change the baseline days, the spike limit, the allowed after-hours share and the electricity tariff. The default tariff of RM 0.50 per kWh is a placeholder, and the savings are estimates.

## Built with

- **Python** and **Tkinter** for the desktop app and its charts
- **pandas** for the analysis
- **Excel (openpyxl)** for data storage and report export
- **PBKDF2-SHA256** with a random salt for password hashing

## Run it

You need Python 3 with Tkinter, which is included in the standard Windows installer.

```
pip install -r requirements.txt
python main.py
```

On the first run, choose **Yes** to load the demo data (3 customers, 5 buildings and 900 readings). Then log in with one of these demo accounts:

| Account | Username | Password |
|---|---|---|
| Administrator | `admin` | `Admin@123` |
| Customer with 2 buildings | `harmoni` | `Demo@1234` |

These logins exist only in the demo data on your own computer. Change them before using the app for anything real.

## Tests

```
python test_day1.py
python test_accounts.py
```

The first script runs 41 checks on data and input validation. The second runs 35 checks on accounts, passwords and keeping each customer's data separate. Both use temporary files, so they do not touch saved data.

## Files

| File | Purpose |
|---|---|
| `main.py` | Starts the app |
| `gui.py`, `auth_gui.py` | Screens, charts and login |
| `analytics.py` | Baseline, waste score, recommendations |
| `data_manager.py` | Reads and writes the Excel data file |
| `validators.py` | Checks user input |
| `auth.py` | Accounts and password security |
| `reports.py` | Text and Excel reports |
| `sample_data.py` | Creates the simulated data |

## Limitations and next steps

- Readings are typed in or simulated. A next step would be to connect real smart meters.
- Data is stored in one Excel file, which suits a small demo. A larger version would need a database.
- The scoring rules have not been tested on data from real buildings.

## AI use

I used ChatGPT to clarify Python concepts, discuss how to organise the app, explain selected functions and improve the wording of the project report.

## Author

Rawaa Haroun, [github.com/rawaa-haroun](https://github.com/rawaa-haroun)
