// ==========================================================
// React Core & Hooks
// ==========================================================
// useState  : Manages component state
// useEffect: Handles lifecycle events such as data fetching
// useMemo  : Optimizes derived data calculations
import React, { useState, useEffect, useMemo } from "react";

// ==========================================================
// HTTP Client
// ==========================================================
// Axios is used to communicate with the Flask backend API
import axios from "axios";

// ==========================================================
// Material UI Components
// ==========================================================
// Used to build responsive layouts, tables, filters, and dashboards
import {
  Box, Card, Typography, Grid, Chip, Avatar, LinearProgress,
  Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
  Stack, IconButton, Paper, FormControl, Select, MenuItem, InputLabel,
  ToggleButton, ToggleButtonGroup, useMediaQuery, useTheme, Tooltip as MuiTooltip
} from "@mui/material";

// ==========================================================
// Material UI Icons
// ==========================================================
// Icons visually represent attendance states and UI actions
import {
  EventAvailable, EventBusy, HomeWork, Schedule, Warning,
  ChevronLeft, ChevronRight, FilterAlt, DateRange, AccessTime,
  ThumbUp, CloudDone, CloudOff, Sync
} from "@mui/icons-material";

// ==========================================================
// Charts & Date Utilities
// ==========================================================
// Recharts is used for visual analytics
// date-fns simplifies date manipulation
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from "recharts";
import { format, addDays, subDays, startOfMonth, endOfMonth, addMonths, subMonths } from "date-fns";

// ==========================================================
// API BASE URL
// ==========================================================
// Matches Android Emulator / local Flask backend
const API_URL = "http://127.0.0.1:5000"; 
// --- HELPER: Format Time (e.g., 65 -> "1h 5m") ---
const formatDuration = (totalMinutes) => {
    if (!totalMinutes || totalMinutes <= 0) return "0m";
    const h = Math.floor(totalMinutes / 60);
    const m = totalMinutes % 60;
    if (h > 0) return `${h}h ${m}m`;
    return `${m}m`;
};

// --- HELPER: Format Time String (ISO to HH:MM) ---
const formatTime = (isoString) => {
    if (!isoString) return "--:--";
    return new Date(isoString).toLocaleTimeString([], {hour: '2-digit', minute:'2-digit'});
};

const AttendanceDashboard = () => {
  // --- STATE ---
  const [viewMode, setViewMode] = useState("day"); 
  const [selectedDate, setSelectedDate] = useState(new Date());
  const [rawRecords, setRawRecords] = useState([]); 
  const [loading, setLoading] = useState(false);
  const [selectedDept, setSelectedDept] = useState("All"); 

  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('sm')); 

  // --- FETCH DATA ---
  useEffect(() => {
    fetchData();
  }, [selectedDate, viewMode]);

  const fetchData = async () => {
    setLoading(true);
    let startStr, endStr;

    if (viewMode === "day") {
        startStr = format(selectedDate, "yyyy-MM-dd");
        endStr = startStr;
    } else {
        const start = startOfMonth(selectedDate);
        const end = endOfMonth(selectedDate);
        startStr = format(start, "yyyy-MM-dd");
        endStr = format(end, "yyyy-MM-dd");
    }

    try {
      const res = await axios.get(`${API_URL}/attendance/by_date?start_date=${startStr}&end_date=${endStr}`);
      if (res.data.status === "success") {
        setRawRecords(res.data.data || []);
      }
    } catch (err) {
      console.error("Fetch error", err);
    }
    setLoading(false);
  };

  // --- MEMOIZED DATA ---
  const departments = useMemo(() => {
      const depts = new Set(rawRecords.map(r => r.department));
      return ["All", ...Array.from(depts).filter(Boolean).sort()];
  }, [rawRecords]);

  const filteredRecords = useMemo(() => {
      if (selectedDept === "All") return rawRecords;
      return rawRecords.filter(r => r.department === selectedDept);
  }, [rawRecords, selectedDept]);

  const stats = useMemo(() => {
      const s = { present: 0, absent: 0, remote: 0, late: 0, early: 0 };
      filteredRecords.forEach(r => {
        if (r.status === "Present") s.present++;
        if (r.status === "Absent") s.absent++;
        if (r.status === "Remote") s.remote++;
        if (r.minutes_late > 0) s.late++; 
        if (r.minutes_early > 0) s.early++; 
      });
      return s;
  }, [filteredRecords]);

  // --- HANDLERS ---
  const handleDateChange = (direction) => {
    if (viewMode === "day") {
        setSelectedDate(prev => direction === "next" ? addDays(prev, 1) : subDays(prev, 1));
    } else {
        setSelectedDate(prev => direction === "next" ? addMonths(prev, 1) : subMonths(prev, 1));
    }
  };

  // --- UI COMPONENTS ---
  const getStatusChip = (row) => {
    if (row.status === "Present" || row.status === "Remote") {
        if (row.minutes_late > 0) {
            return <Chip icon={<Warning />} label={`Late ${formatDuration(row.minutes_late)}`} color="warning" size="small" variant="outlined" sx={{ height: 24, fontSize: '0.65rem' }} />;
        }
        if (row.minutes_early > 0) {
            return <Chip icon={<ThumbUp />} label={`Early ${formatDuration(row.minutes_early)}`} color="primary" size="small" variant="outlined" sx={{ borderColor: '#2196F3', color: '#2196F3', height: 24, fontSize: '0.65rem' }} />;
        }
        if (row.status === "Remote") return <Chip icon={<HomeWork />} label="Remote" color="info" size="small" variant="outlined" sx={{ height: 24 }} />;
        
        return <Chip icon={<EventAvailable />} label="Present" color="success" size="small" variant="filled" sx={{ height: 24 }} />;
    }
    if (row.status === "Absent") return <Chip icon={<EventBusy />} label="Absent" color="error" size="small" sx={{ height: 24 }} />;
    if (row.status === "Off Day") return <Chip label="Off" size="small" sx={{ bgcolor: '#eee', color: '#999', height: 24 }} />;
    return <Chip icon={<Schedule />} label="Scheduled" size="small" sx={{ bgcolor: '#E3F2FD', color: '#1976D2', height: 24 }} />;
  };

  const getSyncIcon = (status) => {
      if (status === 'synced') return <MuiTooltip title="Synced to Salesforce"><CloudDone fontSize="small" color="success" /></MuiTooltip>;
      if (status === 'pending') return <MuiTooltip title="Pending Sync"><Sync fontSize="small" color="warning" /></MuiTooltip>;
      return <MuiTooltip title="Offline / Error"><CloudOff fontSize="small" color="error" /></MuiTooltip>;
  };

  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, pb: 2 }}>
      
      {/* 1. CONTROLS HEADER */}
      <Paper elevation={0} sx={{ p: 2, borderRadius: 3, border: '1px solid #e0e0e0' }}>
        <Stack spacing={2}>
            <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: isMobile ? 1 : 0 }}>
                <Box>
                    <Typography variant={isMobile ? "subtitle1" : "h6"} fontWeight="800" color="#1a237e">Analytics</Typography>
                    <Typography variant="caption" color="text.secondary">
                        {viewMode === 'day' ? format(selectedDate, "EEE, MMM do, yyyy") : format(selectedDate, "MMMM yyyy")}
                    </Typography>
                </Box>
                <ToggleButtonGroup
                    value={viewMode}
                    exclusive
                    onChange={(e, newView) => { if(newView) setViewMode(newView); }}
                    size="small"
                    color="primary"
                    sx={{ height: 32 }}
                >
                    <ToggleButton value="day"><AccessTime fontSize="small" /></ToggleButton>
                    <ToggleButton value="month"><DateRange fontSize="small" /></ToggleButton>
                </ToggleButtonGroup>
            </Stack>

            <Stack direction={isMobile ? "column" : "row"} spacing={isMobile ? 1.5 : 1} alignItems={isMobile ? "flex-start" : "center"} justifyContent="space-between">
                <Stack direction="row" spacing={1} alignItems="center" bgcolor="#f5f5f5" p={0.5} borderRadius={3}>
                    <IconButton onClick={() => handleDateChange("prev")} size="small"><ChevronLeft /></IconButton>
                    <Typography fontWeight="600" variant="body2" sx={{ minWidth: 70, textAlign: 'center' }}>
                        {viewMode === 'day' ? format(selectedDate, "MMM dd") : format(selectedDate, "MMM yy")}
                    </Typography>
                    <IconButton onClick={() => handleDateChange("next")} size="small"><ChevronRight /></IconButton>
                </Stack>

                <FormControl size="small" sx={{ minWidth: 140, width: isMobile ? '100%' : 'auto' }}>
                    <InputLabel>Department</InputLabel>
                    <Select
                        value={selectedDept}
                        label="Department"
                        onChange={(e) => setSelectedDept(e.target.value)}
                        startAdornment={<FilterAlt color="action" fontSize="small" sx={{ mr: 1 }} />}
                    >
                        {departments.map(dept => (
                            <MenuItem key={dept} value={dept}>{dept}</MenuItem>
                        ))}
                    </Select>
                </FormControl>
            </Stack>
        </Stack>
      </Paper>

      {/* 2. STATS CARDS */}
      <Grid container spacing={2}>
        {[
          { title: "Present", val: stats.present, color: "success.main", bg: "#F1F8E9" },
          { title: "Absent", val: stats.absent, color: "error.main", bg: "#FFEBEE" },
          { title: "Remote", val: stats.remote, color: "info.main", bg: "#E3F2FD" },
          { title: "Late > 5m", val: stats.late, color: "warning.main", bg: "#FFF3E0" }
        ].map((stat, i) => (
           <Grid item xs={6} md={3} key={i}> 
             <Card elevation={0} sx={{ p: 2, borderRadius: 3, border: '1px solid #e0e0e0', bgcolor: stat.bg }}>
                 <Typography variant="caption" color="text.secondary">{stat.title}</Typography>
                 <Typography variant="h5" fontWeight="bold" color={stat.color}>{stat.val}</Typography>
             </Card>
           </Grid>
        ))}
      </Grid>

      {/* 3. LATENESS CHART */}
      <Card elevation={0} sx={{ borderRadius: 3, border: '1px solid #e0e0e0' }}>
        <Box sx={{ p: 2, borderBottom: '1px solid #f0f0f0' }}>
            <Typography variant="subtitle1" fontWeight="bold">Lateness Overview</Typography>
        </Box>
        <Box sx={{ p: 1, height: 300, width: '100%' }}>
            {filteredRecords.filter(r => r.minutes_late > 0).length > 0 ? (
                <ResponsiveContainer width="100%" height="100%">
                    <BarChart 
                        data={filteredRecords.filter(r => r.minutes_late > 0)} 
                        layout="vertical"
                        margin={{ top: 5, right: 10, left: isMobile ? 20 : 50, bottom: 5 }} 
                    >
                        <XAxis type="number" hide />
                        <YAxis 
                            type="category" 
                            dataKey={(d) => viewMode === 'month' ? `${d.name} (${d.date.slice(5)})` : d.name} 
                            width={isMobile ? 70 : 90} 
                            tick={{fontSize: isMobile ? 10 : 11}} 
                        />
                        <Tooltip 
                            cursor={{fill: 'transparent'}} 
                            formatter={(value) => [`${formatDuration(value)}`, 'Late Time']} 
                        />
                        <Bar dataKey="minutes_late" radius={[0, 4, 4, 0]} barSize={isMobile ? 15 : 20}>
                            {filteredRecords.filter(r => r.minutes_late > 0).map((entry, index) => (
                                <Cell key={`cell-${index}`} fill={entry.minutes_late > 30 ? "#D32F2F" : "#FFA000"} />
                            ))}
                        </Bar>
                    </BarChart>
                </ResponsiveContainer>
            ) : (
                <Box display="flex" justifyContent="center" alignItems="center" height="100%">
                    <Typography variant="body2" color="text.secondary">No lateness recorded! 🎉</Typography>
                </Box>
            )}
        </Box>
      </Card>

      {/* 4. DETAILED TABLE (UPDATED COLUMNS) */}
      <Card elevation={0} sx={{ borderRadius: 3, border: '1px solid #e0e0e0' }}>
        <Box sx={{ p: 2, borderBottom: '1px solid #f0f0f0' }}>
            <Typography variant="subtitle1" fontWeight="bold">Detailed Log</Typography>
        </Box>
        {loading && <LinearProgress />}
        
        <TableContainer sx={{ maxHeight: 400, overflowX: 'auto' }}>
            <Table stickyHeader size="small"> 
                <TableHead>
                    <TableRow>
                        <TableCell align="center" width={50}>Sync</TableCell>
                        {viewMode === 'month' && <TableCell sx={{ whiteSpace: 'nowrap' }}>Date</TableCell>}
                        <TableCell>Employee</TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>Check In</TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>Break In</TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>Break Out</TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>Check Out</TableCell>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>Status</TableCell>
                    </TableRow>
                </TableHead>
                <TableBody>
                    {filteredRecords.map((row) => (
                        <TableRow key={row.id} hover>
                            {/* Sync Status */}
                            <TableCell align="center">
                                {row.status !== "Absent" && row.status !== "Scheduled" && row.status !== "Off Day" 
                                    ? getSyncIcon(row.sync_status) 
                                    : <Typography variant="caption" color="text.disabled">-</Typography>}
                            </TableCell>

                            {/* Date (Month View) */}
                            {viewMode === 'month' && (
                                <TableCell>
                                    <Typography variant="caption" fontWeight="bold" color="text.secondary">
                                        {row.date.slice(5)}
                                    </Typography>
                                </TableCell>
                            )}

                            {/* Employee */}
                            <TableCell>
                                <Stack direction="row" alignItems="center" spacing={1}>
                                    <Avatar sx={{ width: 24, height: 24, fontSize: 10, bgcolor: 'primary.main', flexShrink: 0 }}>
                                        {row.name ? row.name[0].toUpperCase() : "?"}
                                    </Avatar>
                                    <Box sx={{ overflow: 'hidden' }}>
                                        <Typography variant="body2" fontWeight="600" sx={{ whiteSpace: 'nowrap' }}>
                                            {row.name}
                                        </Typography>
                                        <Typography variant="caption" color="text.secondary" sx={{ display: isMobile ? 'none' : 'block' }}>
                                            {row.department}
                                        </Typography>
                                    </Box>
                                </Stack>
                            </TableCell>

                            {/* Time Columns */}
                            <TableCell><Typography variant="body2" fontWeight="bold">{formatTime(row.check_in)}</Typography></TableCell>
                            <TableCell><Typography variant="body2" color="text.secondary">{formatTime(row.break_in)}</Typography></TableCell>
                            <TableCell><Typography variant="body2" color="text.secondary">{formatTime(row.break_out)}</Typography></TableCell>
                            <TableCell><Typography variant="body2" color="text.secondary">{formatTime(row.check_out)}</Typography></TableCell>
                            
                            {/* Status Chip */}
                            <TableCell>{getStatusChip(row)}</TableCell>
                        </TableRow>
                    ))}
                    {filteredRecords.length === 0 && !loading && (
                        <TableRow><TableCell colSpan={8} align="center">No data available.</TableCell></TableRow>
                    )}
                </TableBody>
            </Table>
        </TableContainer>
      </Card>

    </Box>
  );
};

export default AttendanceDashboard;