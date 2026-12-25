"""Builders for the parts of the Dash app, one module per tab. Each function
takes stored data (or a module's result) and returns Dash components or a
Plotly figure; none of them opens a connection or registers a callback, so
tests call them directly. app.py lays the tabs out and wires the callbacks.

  common     number formats, the empty figure and the dark/light theme
  company    statements, ratios, valuation snapshot, nearest peers, price chart
  dcf        DCF sliders, result panel, sensitivity grid and the 3D value surface
  residual   the residual income card that replaces the DCF for finance filers
  download   the cards' 'Download model (.xlsx)' button and its callbacks
  scenarios  the DCF card's bear, base and bull table and the tornado chart
  screener   range filters, results table and the screener's result
  watchlist  list controls, the table with changes and sparklines, button actions
  library    filing list and passage search results
  ask        the assistant's controls and cited answer
  learn      lessons with worked examples and the 'explain' result
"""
