// ==========================================================
// React Core & Hooks
// ==========================================================
// useState  : Manages component state
// useEffect: Handles lifecycle events (initial loading, side effects)
import React, { useState, useEffect } from "react";

// ==========================================================
// HTTP Client
// ==========================================================
// Axios is used to communicate with the Flask backend API
import axios from "axios";

// ==========================================================
// Material UI Components
// ==========================================================
// These components are used to build the export UI, filters,
// tables, and action buttons.
import {
  Box,
  Card,
  CardHeader,
  Typography,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Button,
  FormControl,
  Select,
  MenuItem,
  InputLabel,
  TextField,
  Stack,
  Chip
} from "@mui/material";

// ==========================================================
// Material UI Icons
// ==========================================================
// Icons used for table view, filtering, and export actions
import { TableView, FilterAlt } from "@mui/icons-material";

// ==========================================================
// Excel Export Library
// ==========================================================
// XLSX is used to generate Excel (.xlsx) files on the client
import * as XLSX from "xlsx";

// ==========================================================
// Capacitor Plugins
// ==========================================================
// Filesystem: Writes files to the device storage (Android / iOS)
// Share      : Opens native share dialog to export files
import { Filesystem, Directory } from "@capacitor/filesystem";
import { Share } from "@capacitor/share";

// ==========================================================
// Helper: Convert ArrayBuffer → Base64 (Required by Capacitor)
// ==========================================================
// Capacitor Filesystem requires base64-encoded file content
const base64ArrayBuffer = (arrayBuffer) => {
  const bytes = new Uint8Array(arrayBuffer);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
};

// ==========================================================
// ExportPanel Component
// ==========================================================
const ExportPanel = () => {

  // --------------------------------------------------------
  // STATE MANAGEMENT
  // --------------------------------------------------------
  const [employees, setEmployees] = useState([]); // List of employee names
  const [logs, setLogs] = useState([]);           // Filtered attendance logs
  const [loading, setLoading] = useState(false); // Loading indicator

  // Filter state (employee + date range)
  const [filters, setFilters] = useState({
    employee: "all",
    startDate: new Date().toISOString().split("T")[0],
    endDate: new Date().toISOString().split("T")[0]
  });

  // --------------------------------------------------------
  // INITIAL DATA LOADING
  // --------------------------------------------------------

  // Load employee list once when component mounts
  useEffect(() => {
    const fetchEmployees = async () => {
      try {
        const res = await axios.get("http://127.0.0.1:5000/employees");
        if (res.data.status === "success") {
          setEmployees(res.data.employees);
        }
      } catch (err) {
        console.error("Failed to load employees", err);
      }
    };
    fetchEmployees();
  }, []);

  // Auto-load logs for all employees on today's date
  // when the tab is first opened
  useEffect(() => {
    handleFilter();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // --------------------------------------------------------
  // FILTER HANDLER
  // --------------------------------------------------------
  // Fetches attendance logs based on selected filters
  const handleFilter = async () => {
    setLoading(true);
    try {
      const params = {
        employee_name: filters.employee,
        start_date: filters.startDate,
        end_date: filters.endDate
      };

      const res = await axios.get("http://127.0.0.1:5000/attendance/filter", {
        params
      });

      if (res.data.status === "success") {
        setLogs(res.data.logs);
      }
    } catch (err) {
      console.error("Filter error", err);
    }
    setLoading(false);
  };

  // --------------------------------------------------------
  // EXPORT TO EXCEL
  // --------------------------------------------------------
  // Generates an Excel file with all attendance fields
  // and shares it using the native device share dialog
  const exportToExcel = async () => {
    if (logs.length === 0) {
      alert("No data to export.");
      return;
    }

    // Map backend data into Excel-friendly structure
    const exportData = logs.map((log) => ({
      Employee: log.employee_name,
      Date: log.date,
      "Check-In": log.check_in ? new Date(log.check_in).toLocaleString() : "—",
      "Check-Out": log.check_out ? new Date(log.check_out).toLocaleString() : "—",
      "Break-In": log.break_in ? new Date(log.break_in).toLocaleString() : "—",
      "Break-Out": log.break_out ? new Date(log.break_out).toLocaleString() : "—",
      "Remote Today": log.is_remote_today ? "Yes" : "No",
      "Off Today": log.is_off_today ? "Yes" : "No",
      "Worked Method": log.worked_method || ""
    }));

    // Create Excel worksheet & workbook
    const ws = XLSX.utils.json_to_sheet(exportData);
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, "Daily Summary");

    // Convert workbook to ArrayBuffer
    const excelBuffer = XLSX.write(wb, { bookType: "xlsx", type: "array" });
    const base64Data = base64ArrayBuffer(excelBuffer);

    // Generate unique filename
    const filename = `Daily_Summary_${Date.now()}.xlsx`;

    try {
      // Write file to device cache directory
      const result = await Filesystem.writeFile({
        path: filename,
        data: base64Data,
        directory: Directory.Cache
      });

      // Open native share dialog
      await Share.share({
        title: "Attendance Summary",
        text: "Daily attendance summary export",
        url: result.uri,
        dialogTitle: "Share Excel Report"
      });
    } catch (error) {
      console.error("Export error", error);
      alert("Could not export file. Check permissions.");
    }
  };

  // ======================================================
  // RENDER
  // ======================================================
  return (
    <Card elevation={0} sx={{ borderRadius: 4, border: "1px solid", borderColor: "divider" }}>

      {/* ==================================================
          HEADER
         ================================================== */}
      <CardHeader
        title={<Typography variant="h6" fontWeight={700}>Attendance Export</Typography>}
        subheader="Daily summary for all employees. Filter by date or employee, then export."
      />

      {/* ==================================================
          FILTER BAR
         ================================================== */}
      <Box sx={{ p: 3, bgcolor: "grey.50", borderBottom: "1px solid", borderColor: "divider" }}>
        <Stack direction={{ xs: "column", md: "row" }} spacing={2} alignItems="center">

          {/* Employee Filter */}
          <FormControl size="small" sx={{ minWidth: 200, bgcolor: "white" }}>
            <InputLabel>Select Employee</InputLabel>
            <Select
              value={filters.employee}
              label="Select Employee"
              onChange={(e) =>
                setFilters((prev) => ({ ...prev, employee: e.target.value }))
              }
            >
              <MenuItem value="all">All Employees</MenuItem>
              {employees.map((emp, idx) => (
                <MenuItem key={idx} value={emp}>
                  {emp}
                </MenuItem>
              ))}
            </Select>
          </FormControl>

          {/* Start Date */}
          <TextField
            label="Start Date"
            type="date"
            size="small"
            sx={{ bgcolor: "white" }}
            InputLabelProps={{ shrink: true }}
            value={filters.startDate}
            onChange={(e) =>
              setFilters((prev) => ({ ...prev, startDate: e.target.value }))
            }
          />

          {/* End Date */}
          <TextField
            label="End Date"
            type="date"
            size="small"
            sx={{ bgcolor: "white" }}
            InputLabelProps={{ shrink: true }}
            value={filters.endDate}
            onChange={(e) =>
              setFilters((prev) => ({ ...prev, endDate: e.target.value }))
            }
          />

          {/* Apply Filter */}
          <Button
            variant="contained"
            startIcon={<FilterAlt />}
            onClick={handleFilter}
            disabled={loading}
          >
            {loading ? "Loading..." : "Apply Filter"}
          </Button>
        </Stack>
      </Box>

      {/* ==================================================
          ACTION BAR
         ================================================== */}
      <Box sx={{ p: 2, display: "flex", justifyContent: "flex-end", gap: 2 }}>
        <Button
          variant="outlined"
          color="success"
          startIcon={<TableView />}
          onClick={exportToExcel}
          disabled={logs.length === 0}
        >
          Export Excel
        </Button>
      </Box>

      {/* ==================================================
          RESULTS TABLE
         ================================================== */}
      <TableContainer sx={{ maxHeight: 520 }}>
        <Table stickyHeader size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 600 }}>Employee</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Date</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Check-In</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Check-Out</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Break-In</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Break-Out</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Remote Today?</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Off Today?</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Worked Method</TableCell>
            </TableRow>
          </TableHead>

          <TableBody>
            {logs.length === 0 ? (
              <TableRow>
                <TableCell colSpan={9} align="center" sx={{ py: 4 }}>
                  <Typography variant="body2" color="text.secondary">
                    No records for this filter.
                  </Typography>
                </TableCell>
              </TableRow>
            ) : (
              logs.map((log, index) => (
                <TableRow key={index} hover>
                  <TableCell>{log.employee_name}</TableCell>
                  <TableCell>{log.date}</TableCell>
                  <TableCell>
                    {log.check_in ? new Date(log.check_in).toLocaleString() : "—"}
                  </TableCell>
                  <TableCell>
                    {log.check_out ? new Date(log.check_out).toLocaleString() : "—"}
                  </TableCell>
                  <TableCell>
                    {log.break_in ? new Date(log.break_in).toLocaleString() : "—"}
                  </TableCell>
                  <TableCell>
                    {log.break_out ? new Date(log.break_out).toLocaleString() : "—"}
                  </TableCell>
                  <TableCell>
                    <Chip
                      label={log.is_remote_today ? "Yes" : "No"}
                      color={log.is_remote_today ? "info" : "default"}
                      size="small"
                    />
                  </TableCell>
                  <TableCell>
                    <Chip
                      label={log.is_off_today ? "Off" : "Working"}
                      color={log.is_off_today ? "warning" : "success"}
                      size="small"
                    />
                  </TableCell>
                  <TableCell>{log.worked_method}</TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </TableContainer>
    </Card>
  );
};

export default ExportPanel;
