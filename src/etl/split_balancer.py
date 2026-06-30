"""Two-way rounding balance helpers for K-2 split outputs."""

import pandas as pd


def _num(series):
    return pd.to_numeric(series, errors="coerce")


def _column_targets(valid: pd.DataFrame) -> pd.Series:
    columns = valid.groupby("_k2_row_id", sort=False)["percentage"].first()
    group_total = _num(valid.groupby("joinID", sort=False)["rAllocation"].first()).sum()
    exact_targets = columns * group_total
    targets = exact_targets.round().astype(int)

    diff = int(round(group_total - targets.sum()))
    if diff != 0 and not targets.empty:
        plug_col = exact_targets.abs().idxmax()
        targets.loc[plug_col] += diff

    return targets


def _choose_cell(exact: pd.DataFrame, rounded: pd.DataFrame, row_diff: pd.Series, col_diff: pd.Series, sign: int):
    rows = row_diff[row_diff * sign > 0].index
    cols = col_diff[col_diff * sign > 0].index
    candidates = exact.loc[rows, cols]

    if sign > 0:
        scores = candidates - rounded.loc[rows, cols]
    else:
        scores = rounded.loc[rows, cols] - candidates

    stacked = scores.stack(dropna=False)
    return stacked.idxmax()


def _row_transfer(exact: pd.DataFrame, rounded: pd.DataFrame, row_diff: pd.Series):
    add_row = row_diff[row_diff > 0].index[0]
    subtract_row = row_diff[row_diff < 0].index[0]
    scores = (exact.loc[add_row] - rounded.loc[add_row]) + (rounded.loc[subtract_row] - exact.loc[subtract_row])
    return add_row, subtract_row, scores.idxmax()


def _column_transfer(exact: pd.DataFrame, rounded: pd.DataFrame, col_diff: pd.Series):
    add_col = col_diff[col_diff > 0].index[0]
    subtract_col = col_diff[col_diff < 0].index[0]
    scores = (exact[add_col] - rounded[add_col]) + (rounded[subtract_col] - exact[subtract_col])
    return scores.idxmax(), add_col, subtract_col


def _apply_same_sign_move(exact: pd.DataFrame, rounded: pd.DataFrame, row_diff: pd.Series, col_diff: pd.Series, sign: int) -> None:
    row_id, col_id = _choose_cell(exact, rounded, row_diff, col_diff, sign)
    rounded.loc[row_id, col_id] += sign
    row_diff.loc[row_id] -= sign
    col_diff.loc[col_id] -= sign


def _apply_row_transfer(exact: pd.DataFrame, rounded: pd.DataFrame, row_diff: pd.Series) -> None:
    add_row, subtract_row, col_id = _row_transfer(exact, rounded, row_diff)
    rounded.loc[add_row, col_id] += 1
    rounded.loc[subtract_row, col_id] -= 1
    row_diff.loc[add_row] -= 1
    row_diff.loc[subtract_row] += 1


def _apply_column_transfer(exact: pd.DataFrame, rounded: pd.DataFrame, col_diff: pd.Series) -> None:
    row_id, add_col, subtract_col = _column_transfer(exact, rounded, col_diff)
    rounded.loc[row_id, add_col] += 1
    rounded.loc[row_id, subtract_col] -= 1
    col_diff.loc[add_col] -= 1
    col_diff.loc[subtract_col] += 1


def _is_balanced(row_diff: pd.Series, col_diff: pd.Series) -> bool:
    return (row_diff == 0).all() and (col_diff == 0).all()


def _apply_next_move(exact: pd.DataFrame, rounded: pd.DataFrame, row_diff: pd.Series, col_diff: pd.Series) -> bool:
    if (row_diff > 0).any() and (col_diff > 0).any():
        _apply_same_sign_move(exact, rounded, row_diff, col_diff, 1)
        return True
    if (row_diff < 0).any() and (col_diff < 0).any():
        _apply_same_sign_move(exact, rounded, row_diff, col_diff, -1)
        return True
    if (row_diff != 0).any() and (col_diff == 0).all():
        _apply_row_transfer(exact, rounded, row_diff)
        return True
    if (col_diff != 0).any() and (row_diff == 0).all():
        _apply_column_transfer(exact, rounded, col_diff)
        return True
    return False


def _balance_matrix(exact: pd.DataFrame, row_targets: pd.Series, col_targets: pd.Series) -> pd.DataFrame:
    rounded = exact.round().astype(int)
    row_diff = row_targets - rounded.sum(axis=1)
    col_diff = col_targets - rounded.sum(axis=0)

    max_iterations = int(row_diff.abs().sum() + col_diff.abs().sum()) + exact.size + 1
    for _ in range(max_iterations):
        if _is_balanced(row_diff, col_diff):
            return rounded

        if not _apply_next_move(exact, rounded, row_diff, col_diff):
            raise RuntimeError("Unable to find a valid K-2 split balancing move")

    raise RuntimeError("Unable to balance K-2 split matrix within iteration limit")


def balance_k2_split(merged: pd.DataFrame, group_keys: list[str], output_col: str) -> pd.Series:
    """Return a rounded split column balanced by partner and K-2 detail row."""
    result = pd.Series(pd.NA, index=merged.index, dtype="Float64")

    for _, group in merged.groupby(group_keys, dropna=False, sort=False):
        valid = group[group["percentage"].notna() & group["_k2_row_id"].notna()].copy()
        if valid.empty:
            continue

        row_targets = _num(valid.groupby("joinID", sort=False)["rAllocation"].first()).round().astype(int)
        col_targets = _column_targets(valid)
        exact_values = _num(valid["rAllocation"]) * _num(valid["percentage"])

        exact = pd.DataFrame(
            {
                "joinID": valid["joinID"].to_numpy(),
                "_k2_row_id": valid["_k2_row_id"].to_numpy(),
                "exact": exact_values.to_numpy(),
            }
        ).pivot(index="joinID", columns="_k2_row_id", values="exact")

        balanced = _balance_matrix(exact, row_targets.loc[exact.index], col_targets.loc[exact.columns])
        balanced_values = balanced.stack().rename(output_col)
        row_keys = pd.MultiIndex.from_frame(valid[["joinID", "_k2_row_id"]])
        result.loc[valid.index] = row_keys.map(balanced_values).astype(float)

    return result