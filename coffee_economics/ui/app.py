"""Local weekly feed and transparent roaster price comparisons."""

from coffee_economics.paths import CONFIG, ROOT

import json

import pandas as pd
import streamlit as st

from coffee_economics.weekly import (FEED_COLUMNS, add_changes, prepare_inventory, prior_inventory,
                    rank_coffees, read_preferences, read_snapshot, roaster_summary)

st.set_page_config(page_title="Coffee weekly", page_icon="☕", layout="wide")
st.title("☕ Coffee weekly")
st.caption("What’s available, what matches your taste, and who charges less per bag.")

st.sidebar.header("Your feed")
uploaded = st.sidebar.file_uploader("Or upload a scraper CSV", type="csv")
snapshots = sorted((ROOT / "data").glob("raw_data_*.csv"), reverse=True)
source = None
if uploaded is not None:
    raw = pd.read_csv(uploaded, dtype={"Variant ID": str, "Product ID": str})
elif snapshots:
    source = st.sidebar.selectbox("Snapshot", snapshots, format_func=lambda p: p.name)
    raw = read_snapshot(source)
else:
    st.info("Run `./coffee weekly` to fetch the roasters and create your first feed.")
    st.stop()

required = {"Roaster", "Bean Name", "Price ($)", "Weight (g)", "URL"}
if not required.issubset(raw.columns):
    st.error(f"Missing CSV columns: {', '.join(sorted(required - set(raw.columns)))}")
    st.stop()

preferences_text = st.sidebar.text_area("Preferences (one per line)", "\n".join(read_preferences()),
                                        help="Saved weekly preferences live in config/pref.txt. Edits here preview the ranking.")
preferences = [line.split("#", 1)[0].strip() for line in preferences_text.splitlines() if line.split("#", 1)[0].strip()]
bag_group = st.sidebar.selectbox("Bag size", ["Standard offers", "Retail (150–500g)", "Small (≤150g)", "Bulk (>500g)", "All"])
max_age_days = st.sidebar.number_input("Maximum catalog age (days)", min_value=1, value=7)
ranked = rank_coffees(raw, preferences, bag_group, max_age_days=max_age_days)
previous = prior_inventory(ROOT / "data", source) if source else pd.DataFrame()
ranked, _ = add_changes(ranked, raw, previous)

if source:
    st.caption(f"Catalog snapshot: {source.name}. Refresh with ./coffee weekly; run weekly with cron (see README).")
    status_path = source.with_suffix(".status.json")
    if status_path.exists():
        statuses = json.loads(status_path.read_text())
        failed = [s for s in statuses if s["status"] != "ok"]
        if failed:
            st.warning("Missing sources: " + ", ".join(s["roaster"] for s in failed) + ". These have been excluded from comparisons.")
        with st.expander("Source coverage"):
            st.dataframe(pd.DataFrame(statuses), hide_index=True, width="stretch")
if "Currency" not in raw:
    st.warning("This older CSV has no currency metadata. Price comparisons are disabled until you run ./coffee weekly.")

# Benchmarks are computed before display filters, so selecting a roaster cannot change its value rating.
currencies = sorted(ranked["Currency"].unique())
selected_currencies = st.sidebar.multiselect("Currencies", currencies, default=currencies)
roasters = sorted(ranked["Roaster"].unique())
if st.sidebar.checkbox("Northeast roasters only"):
    northeast = {"Maine", "New Hampshire", "Vermont", "Massachusetts", "Rhode Island", "Connecticut", "New York", "New Jersey", "Pennsylvania"}
    configured = json.loads((CONFIG / "roasters.json").read_text())
    northeast_names = {r["name"] for r in configured if r.get("state") in northeast}
    roasters = [name for name in roasters if name in northeast_names]
selected_roasters = st.sidebar.multiselect("Roasters", roasters, default=roasters)
view = ranked[ranked["Currency"].isin(selected_currencies) & ranked["Roaster"].isin(selected_roasters)]
for label in ["Coffee type", "Variety", "Process group"]:
    choices = sorted(view[label].unique())
    chosen = st.sidebar.multiselect(label, choices, default=choices)
    view = view[view[label].isin(chosen)]
if st.sidebar.checkbox("Recent catalog checks only"):
    view = view[view["Freshness"] == "Recent catalog check"]
if st.sidebar.checkbox("Preference matches only"):
    view = view[view["Preference score"] > 0]
if st.sidebar.checkbox("New, restocked or changed only"):
    view = view[~view["Change"].isin(["Unchanged", "First check"])]

left, middle, right = st.columns(3)
left.metric("Available coffees", len(view))
middle.metric("Matching your preferences", int((view["Preference score"] > 0).sum()))
right.metric("Roasters", view["Roaster"].nunique())
st.caption("Prices exclude shipping, tax and discounts. Per 250g is an equivalent price; actual bags can differ. "
           "Currency groups, bag bands, blends and field blends are kept separate. Lower price does not measure cup quality.")
st.caption("Catalog and page checks record retrieval time, not bean freshness. Harvest dates and listing updates are not roast dates. "
           "Blank metadata means not disclosed. Roast dates are shown as listed; omitted years remain unknown. "
           "Rest advice comes from the source. A ‘rested’ label does not verify batch age.")
if (view["Freshness"] != "Recent catalog check").any():
    st.warning("Some catalog checks are stale or have unknown/future dates. These listings have no price rating and cannot influence benchmarks.")

with st.expander("How the value comparison works"):
    st.write("Each coffee is compared with other roasters in the same currency, bag-size band, decaf status and declared coffee type. "
             "Blends, field blends, single-origin lots and unknown types stay separate. Prefer variety + process, then variety, "
             "then process, then a shared preference, then the same type in the size band. "
             "Each comparison needs three coffees from two other roasters. Broader fallbacks disclose what is uncontrolled. "
             "Only recent catalog checks can receive or influence ratings. Take each peer roaster’s median price, then the median "
             "of those medians. At least 15% cheaper is ‘Lower price’; at least 15% more is ‘Higher price’. "
             "The comparison column shows the baseline, and peer counts show how much evidence supports it. "
             "Standard offers selects one bag per coffee: retail first, otherwise small, otherwise bulk. "
             "Within a band it chooses nearest to 250g. All sizes shows one offer per band. "
             "Comparisons stay fixed when you filter the display.")

columns = {"URL": st.column_config.LinkColumn("Buy / details", display_text="View coffee"),
           "Price ($)": st.column_config.NumberColumn("Bag price", format="%.2f"),
           "Price /250g": st.column_config.NumberColumn(format="%.2f"),
           "Peer median /250g": st.column_config.NumberColumn(format="%.2f"),
           "Vs peers (%)": st.column_config.NumberColumn(format="%+.1f%%")}
st.subheader("Your preference matches")
matches = view[view["Preference score"] > 0]
if matches.empty:
    st.info("No matches in this selection. Try another bag size or edit your preferences.")
else:
    st.dataframe(matches.reindex(columns=FEED_COLUMNS), hide_index=True, column_config=columns, width="stretch")

st.subheader("Roasters compared")
st.caption("Split by currency, size band, coffee type and process. Varieties and lots can still differ within a row; check individual coffees below.")
st.dataframe(roaster_summary(view), hide_index=True, width="stretch")

st.subheader("All available coffees")
st.dataframe(view.reindex(columns=FEED_COLUMNS), hide_index=True, column_config=columns, width="stretch")
st.download_button("Download this feed", view.reindex(columns=FEED_COLUMNS).to_csv(index=False), "coffee-feed.csv", "text/csv")

inventory = prepare_inventory(raw)
unknown = inventory[inventory["Available"] & (~inventory["Weight (g)"].gt(0) | inventory["Weight (g)"].eq(float("inf")))]
if not unknown.empty:
    with st.expander(f"{len(unknown)} available variants without usable bag weights (excluded)"):
        st.dataframe(unknown[["Roaster", "Bean Name", "Variant", "URL"]] if "Variant" in unknown else unknown[["Roaster", "Bean Name", "URL"]], hide_index=True, width="stretch")
