"""The 'Download model (.xlsx)' button of the DCF and residual income cards
(workbook.py): the button, the download, the line under it and the two
callbacks, which read the sliders as they stand when the button is clicked."""

from __future__ import annotations

import dash_bootstrap_components as dbc
from dash import ALL, Input, Output, State, dcc, html, no_update

from .. import valuation as val
from .. import workbook as xw


def download_button(prefix: str, what: str) -> html.Div:
    """The button of one valuation card ('dcf' or 'ri'), its download and the
    line that says what was written or why nothing was."""
    return html.Div([
        dbc.Button("Download model (.xlsx)", id=f"{prefix}-download-btn", color="primary",
                   outline=True, size="sm", className="mt-2"),
        dcc.Download(id=f"{prefix}-download"),
        html.Div(f"An Excel workbook of the {what} at these slider positions: inputs with their "
                 "sources, every other cell a formula.", id=f"{prefix}-download-note",
                 className="small text-muted mt-1", **{"aria-live": "polite"}),
    ])


def download_model(con, ticker: str, overrides: dict, kind: str,
                   peer_tickers: list[str] | None = None, changed: str | None = None) -> tuple:
    """(what dcc.Download sends, the note under the button) for one click.
    kind is 'dcf' or 'ri'. Nothing is sent when the card shows no value.
    The DCF workbook's exit multiple comes from peer_tickers (the fitted
    peer model's when None); `changed` is the line of changed assumptions
    under the Inputs sheet's title (address.changed_line)."""
    try:
        data = (xw.company_dcf_xlsx(con, ticker, overrides, peer_tickers, changed) if kind == "dcf"
                else xw.company_ri_xlsx(con, ticker, overrides, changed))
    except xw.NotAvailable as e:
        return None, f"No model to download: {e}."
    name = xw.filename(ticker, "dcf" if kind == "dcf" else "residual-income")
    sheets = xw.sheet_names(data)
    return dcc.send_bytes(data, name), (f"Wrote {name}: " + ", ".join(sheets[:-1])
                                        + f" and {sheets[-1]} sheets.")


def register(app, db, peer_tickers=None) -> None:
    """The two buttons' callbacks. The workbook holds the values the card
    shows at the sliders and switches as they are; peer_tickers(ticker)
    gives the peers of the exit multiple (the app's fitted model)."""
    # Imported here: the two cards, which address.py reads, import download_button from this module.
    from . import address

    @app.callback(Output("dcf-download", "data"), Output("dcf-download-note", "children"),
                  Input("dcf-download-btn", "n_clicks"), State("ticker", "value"),
                  State({"type": "dcf", "key": ALL}, "value"),
                  *(State(s.element, "value") for s in address.SWITCHES), prevent_initial_call=True)
    def _dcf_download(n, ticker, values, *switches):
        if not n:
            return no_update, no_update
        con = db.cursor()
        inputs = val.company_inputs(con, ticker)
        p = address.position_from(values, [], switches)
        data, note = download_model(con, ticker, address.overrides(inputs, p), "dcf",
                                    peer_tickers(ticker) if peer_tickers else None,
                                    address.changed_line(address.changes(inputs, p)))
        return (data if data is not None else no_update), note

    @app.callback(Output("ri-download", "data"), Output("ri-download-note", "children"),
                  Input("ri-download-btn", "n_clicks"), State("ticker", "value"),
                  State({"type": "ri", "key": ALL}, "value"), prevent_initial_call=True)
    def _ri_download(n, ticker, values):
        if not n:
            return no_update, no_update
        con = db.cursor()
        inputs = val.company_inputs(con, ticker)
        p = address.position_from([], values, [])
        data, note = download_model(con, ticker, address.overrides(inputs, p), "ri",
                                    changed=address.changed_line(address.changes(inputs, p)))
        return (data if data is not None else no_update), note
