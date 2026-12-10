"""NWDP bulk acquisition (groundwater level and rainfall) for AquaViz Model 3.

Independent of the India-WRIS collectors: own configuration (config/nwdp_bulk.json), checkpoint
(data/checkpoints/nwdp_bulk.sqlite), lock, raw store (data/raw/nwdp) and outputs. It never opens another
collector's checkpoint for writing.
"""
