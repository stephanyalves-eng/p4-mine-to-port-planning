// Power Query parameter. DataRoot: absolute folder of the exported CSVs, e.g.
//   C:\path\to\p4-mine-to-port-planning\dashboard\data
// Build it with: python -m src.dashboard_extract
"<REPO>\dashboard\data" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]
