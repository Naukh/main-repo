import streamlit as st
import math
import pandas as pd
from core.db import (
    fetch_entries,
    ensure_db_exists,
    fetch_distinct_categories_subcategories,
    bulk_update_rows,
    bulk_delete,
    update_entry_amount,
)
from core.logic import evaluate_calculation
from components.quit_botton import quit_button

st.set_page_config(page_title="View/Edit", layout="wide")

def run():
    st.title("📋 View & Edit Entries")
    if "calculator_saved" in st.session_state:
        st.success(st.session_state.pop("calculator_saved"))

    # -------------------------------
    # Ensure database folder & table exist
    # -------------------------------
    ensure_db_exists()

    # -------------------------------
    # Fetch all entries
    # -------------------------------
    df_all = fetch_entries()
    if df_all.empty:
        st.info("No entries in database.")
        return

    # -------------------------------
    # Filter options
    # -------------------------------
    months = sorted(df_all["month"].dropna().unique(), reverse=True)
    categories, cat_subpairs = fetch_distinct_categories_subcategories()
    categories = sorted(categories)
    subcategories = sorted({sc for _, sc in cat_subpairs})

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        month_filter = st.selectbox("Filter by month (optional)", ["-- all --"] + months, index=0)

    with col2:
        category_filter = st.selectbox("Filter by category (optional)", ["-- all --"] + categories, index=0)

    with col3:
        subcategory_filter = st.selectbox("Filter by subcategory (optional)", ["-- all --"] + subcategories, index=0)

    with col4:
        entry_type_filter = st.selectbox("Entry type", ["-- all --", "budget", "income"], index=0)

    # -------------------------------
    # Apply filters
    # -------------------------------
    month_val = None if month_filter == "-- all --" else month_filter
    cat_val = None if category_filter == "-- all --" else category_filter
    sub_val = None if subcategory_filter == "-- all --" else subcategory_filter
    et_val = None if entry_type_filter == "-- all --" else entry_type_filter

    df = fetch_entries(month=month_val, category=cat_val, subcategory=sub_val, entry_type=et_val)

    if df.empty:
        st.info("No rows match your filters.")
        return

    st.write("Edit inline and click **Save changes**:")

    # -------------------------------
    # Editable table
    # -------------------------------
    editable_df = st.data_editor(
        df,
        key="entries_editor",
        width="stretch",
        num_rows="dynamic",
        disabled=["id"],
        column_config={
            "entry_type": st.column_config.SelectboxColumn("Entry Type", options=["budget", "income"]),
            "category": st.column_config.SelectboxColumn("Category", options=categories),
            "subcategory": st.column_config.SelectboxColumn("Subcategory", options=subcategories),
        },
    )

    # -------------------------------
    # Detect modified rows
    # -------------------------------
    merged = editable_df.merge(df, on="id", suffixes=("_new", "_orig"))

    fields = [
        "month", "entry_type", "date", "category", "subcategory",
        "description", "budgeted", "actual", "account", "notes",
    ]
    changed_mask = pd.Series(False, index=merged.index)
    for field in fields:
        new, original = merged[f"{field}_new"], merged[f"{field}_orig"]
        same = new.eq(original).fillna(False) | (new.isna() & original.isna())
        changed_mask |= ~same

    changed_rows = merged[changed_mask]
    st.write(f"**{len(changed_rows)} row(s) changed.**")

    # -------------------------------
    # Save changes button
    # -------------------------------
    if not changed_rows.empty and st.button("Save changes"):
        to_update = changed_rows[[
            "month_new", "entry_type_new", "date_new", "category_new", "subcategory_new",
            "description_new", "budgeted_new", "actual_new", "account_new", "notes_new", "id"
        ]].copy()

        to_update.columns = [
            "month", "entry_type", "date", "category", "subcategory",
            "description", "budgeted", "actual", "account", "notes", "id"
        ]

        updated = bulk_update_rows(to_update)
        st.success(f"Updated {updated} rows.")

    with st.expander("Calculator"):
        st.caption("Enter an expression to replace the selected saved amount with its result.")
        if not changed_rows.empty or len(editable_df) != len(df):
            st.warning("Save or discard table edits before using the calculator.")
        else:
            entry_id = st.selectbox("Entry ID", df["id"].tolist())
            field = st.selectbox("Amount field", ["budgeted", "actual"], index=1)
            expression = st.text_input(
                "Expression", placeholder="4000+1000-2000", max_chars=256,
                help="Use +, -, *, /, and parentheses.",
            )
            current_value = df.loc[df["id"] == entry_id, field].iloc[0]

            try:
                saved_amount = float(current_value)
            except (TypeError, ValueError):
                saved_amount = float("nan")

            if not math.isfinite(saved_amount):
                st.error("The saved amount is not a finite number.")
            elif expression.strip():
                try:
                    result = evaluate_calculation(expression)
                    new_value = float(result)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    if not math.isfinite(new_value):
                        st.error("The result is too large to save.")
                    elif result != 0 and new_value == 0:
                        st.error("The result is too small to save.")
                    else:
                        st.write(f"Saved value: {current_value}. Result: {new_value}")
                        confirmation_key = f"calculator_confirm_{entry_id}_{field}_{expression}_{current_value}"
                        confirmed = st.checkbox("Confirm saving this result", key=confirmation_key)
                        if st.button("Save calculator result", disabled=not confirmed):
                            if update_entry_amount(int(entry_id), field, saved_amount, new_value):
                                st.session_state["calculator_saved"] = (
                                    f"Updated {field} for entry {entry_id} to {new_value}."
                                )
                                st.rerun()
                            else:
                                st.error("The entry changed or was deleted. Refresh the page and try again.")

    # -------------------------------
    # Delete rows
    # -------------------------------
    st.write("---")
    ids = st.multiselect("Select rows to delete (by ID)", df["id"].tolist())

    if ids and st.button("Delete selected"):
        deleted = bulk_delete(ids)
        st.success(f"Deleted {deleted} row(s).")

run()
quit_button()
