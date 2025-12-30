// ==============================
// Core React Imports
// ==============================
import React, { useState, useEffect } from "react";
import axios from "axios"; // Ensure axios is installed or use fetch

// ==============================
// Material UI – Core Imports
// ==============================
import { 
  Box, 
  CssBaseline, 
  Typography, 
  AppBar, 
  Toolbar, 
  Container,
  IconButton,
  useMediaQuery,
  useTheme,
  Drawer,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Avatar,
  Stack,
  Badge,
  GlobalStyles,
  Menu,             
  MenuItem,         
  Divider,          
  Chip,
  Button,
  Tooltip
} from "@mui/material";

// ==============================
// Material UI – Icons
// ==============================
import { 
  FaceRetouchingNatural, 
  Assessment,
  Dashboard as DashboardIcon,
  NotificationsOutlined,
  Menu as MenuIcon,
  FileDownload as FileDownloadIcon,
  PersonAdd,
  WarningAmberRounded, 
  AccessTime,
  DeleteOutline,   // <--- NEW: For individual delete
  DeleteSweep      // <--- NEW: For Clear All
} from "@mui/icons-material";

import { createTheme, ThemeProvider, alpha } from "@mui/material/styles";

// ==============================
// Internal Application Components
// ==============================
import CameraFeeds from "./CameraFeeds.jsx";
import AttendanceModal from "./AttendanceLogsTab.jsx";
import AttendancePanel from "./AttendanceLogs_Today.jsx";
import RegistrationPanel from "./RegistrationTab.jsx";
import ExportPanel from "./ExportTab.jsx";

// ==========================================================
// Theme Definition
// ==========================================================
const customTheme = createTheme({
  palette: {
    primary: { main: '#2563eb', light: '#60a5fa', dark: '#1e40af' },
    secondary: { main: '#10b981' },
    error: { main: '#ef4444' },
    background: { default: '#f3f4f6', paper: '#ffffff' },
    text: { primary: '#111827', secondary: '#6b7280' }
  },
  shape: { borderRadius: 16 },
  typography: {
    fontFamily: '"Inter", "Roboto", "Helvetica", "Arial", sans-serif',
    h5: { fontWeight: 600 },
    button: { textTransform: 'none', fontWeight: 600 },
  },
});

const SIDEBAR_WIDTH = 280;
const APPBAR_HEIGHT_DESKTOP = 80;
const APPBAR_HEIGHT_MOBILE = 64;

// ==========================================================
// Root Application Component
// ==========================================================
function App() {

  const [activeTab, setActiveTab] = useState("live"); 
  const [spoofLogs, setSpoofLogs] = useState([]); 

  // Notification Dropdown State
  const [anchorEl, setAnchorEl] = useState(null);
  const openNotifications = Boolean(anchorEl);

  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('md'));
  const [mobileOpen, setMobileOpen] = useState(false);

  // ======================================================
  // Polling Logic
  // ======================================================
  const fetchSpoofLogs = async () => {
    try {
      const response = await axios.get('http://localhost:5000/get_spoofed_logs');
      if (response.data.status === 'success') {
         setSpoofLogs(response.data.logs);
      }
    } catch (error) {
      console.error("Failed to fetch security logs", error);
    }
  };

  useEffect(() => {
    fetchSpoofLogs();
    const interval = setInterval(fetchSpoofLogs, 5000);
    return () => clearInterval(interval);
  }, []);

  // ==================================================
  // 🔹 NEW: Delete Handlers
  // ==================================================
  // ==================================================
  // 🔹 UPDATED: Delete Handlers
  // ==================================================
  
  // 1. Delete Single Notification (Fix: Keeps menu open)
// ==================================================
  // 🔹 DELETE SINGLE NOTIFICATION
 // ==================================================
// ==================================================
  // 🔹 DELETE SINGLE NOTIFICATION (Corrected Syntax)
  // ==================================================
  const handleDeleteOne = async (e, id) => {
    e.stopPropagation(); 
    e.preventDefault(); 

    // Debugging: Check if ID is real
    if (!id) {
        console.error("❌ Error: Log ID is undefined. Cannot delete.");
        return;
    }

    try {  // ✅ FIX: Use '{' here, not ':'
        // 1. Optimistic UI Update
        setSpoofLogs(prev => prev.filter(log => log.id !== id));

        // 2. Call the NEW Python Route
        await axios.delete(`http://localhost:5000/attendanceNotif/${id}`);
        
        console.log(`✅ Deleted notification ID: ${id}`);

    } catch (error) {
        console.error("Failed to delete log", error);
        fetchSpoofLogs(); // Revert UI if failed
    }
  };

  // 2. Clear All Notifications (Fix: Keeps menu open)
  const handleClearAll = async (e) => {
    // 🛑 Prevent menu closing
    if (e) {
      e.stopPropagation();
      e.preventDefault();
    }

    if(!window.confirm("Are you sure you want to clear all spoofing alerts?")) return;
    
    try {
        setSpoofLogs([]); // Clear UI immediately
        
        await axios.delete('http://localhost:5000/attendance/spoof/all');
        
        // Optional: If you WANT it to close after clearing, uncomment this:
        // setAnchorEl(null); 
    } catch (error) {
        console.error("Failed to clear logs", error);
        fetchSpoofLogs();
    }
  };

  // ==================================================
  // Navigation Handlers
  // ==================================================
  const handleNotificationClick = (event) => setAnchorEl(event.currentTarget);
  const handleNotificationClose = () => setAnchorEl(null);
  const handleDrawerToggle = () => setMobileOpen(!mobileOpen);

  const navItems = [
    { id: 'live', label: 'Live Dashboard', icon: <DashboardIcon /> },
    { id: 'reports', label: 'Analytics & Reports', icon: <Assessment /> },
    { id: 'export', label: 'Data Export', icon: <FileDownloadIcon /> },
    { id: 'register', label: 'Register Face', icon: <PersonAdd /> },
  ];

  const drawerContent = (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <Box sx={{ p: 4, display: 'flex', alignItems: 'center', gap: 2 }}>
        <Box sx={{ width: 40, height: 40, bgcolor: 'primary.main', borderRadius: '12px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <FaceRetouchingNatural sx={{ color: 'white' }} />
        </Box>
        <Typography variant="h6" color="text.primary">FaceSecure</Typography>
      </Box>

      <List sx={{ px: 2, flexGrow: 1 }}>
        {navItems.map((item) => (
          <ListItemButton
            key={item.id}
            selected={activeTab === item.id}
            onClick={() => { setActiveTab(item.id); if(isMobile) setMobileOpen(false); }}
            sx={{
              borderRadius: '12px', mb: 1, py: 1.5,
              color: activeTab === item.id ? 'primary.main' : 'text.secondary',
              bgcolor: activeTab === item.id ? alpha(theme.palette.primary.main, 0.08) : 'transparent',
              '&:hover': { bgcolor: alpha(theme.palette.primary.main, 0.04) },
            }}
          >
            <ListItemIcon sx={{ minWidth: 40, color: 'inherit' }}>{item.icon}</ListItemIcon>
            <ListItemText primary={item.label} primaryTypographyProps={{ fontWeight: activeTab === item.id ? 600 : 500 }} />
          </ListItemButton>
        ))}
      </List>
    </Box>
  );

  return (
    <ThemeProvider theme={customTheme}>
      <CssBaseline />
      <GlobalStyles styles={{ 'html, body': { width: '100%', height: '100%', margin: 0, padding: 0, overflowX: 'hidden' } }} />

      <Box sx={{ display: 'flex', minHeight: '100vh', width: '100vw', overflow: 'hidden' }}>

        {/* ======================= APP BAR ======================= */}
        <AppBar 
          position="fixed"
          sx={{
            width: { md: `calc(100% - ${SIDEBAR_WIDTH}px)` },
            ml: { md: `${SIDEBAR_WIDTH}px` },
            bgcolor: alpha(theme.palette.background.default, 0.95),
            backdropFilter: 'blur(12px)',
            boxShadow: 'none',
            borderBottom: '1px solid',
            borderColor: 'divider',
            color: 'text.primary',
            height: { xs: APPBAR_HEIGHT_MOBILE, md: APPBAR_HEIGHT_DESKTOP },
            zIndex: theme.zIndex.drawer + 1
          }}
        >
          <Toolbar sx={{ height: '100%' }}>
            <IconButton color="inherit" edge="start" onClick={handleDrawerToggle} sx={{ mr: 2, display: { md: 'none' } }}>
              <MenuIcon />
            </IconButton>

            <Box sx={{ flexGrow: 1 }}>
              <Typography variant="h5" sx={{ fontSize: { xs: '1.1rem', md: '1.5rem' } }}>
                {activeTab === 'live' && 'Dashboard Overview'}
                {activeTab === 'reports' && 'Attendance Analytics'}
                {activeTab === 'export' && 'Data Export'}
                {activeTab === 'register' && 'Face Registration'}
              </Typography>
            </Box>

            {/* ================================================== */}
            {/* NOTIFICATION BELL & DROPDOWN AREA                  */}
            {/* ================================================== */}
            <Stack direction="row" spacing={1} alignItems="center">
              <IconButton 
                color="inherit" 
                onClick={handleNotificationClick}
                sx={{ bgcolor: 'white', border: '1px solid', borderColor: 'divider' }}
              >
                <Badge badgeContent={spoofLogs.length} color="error">
                    <NotificationsOutlined fontSize="small" />
                </Badge>
              </IconButton>
              
              {/* DROPDOWN MENU */}
              <Menu
                anchorEl={anchorEl}
                open={openNotifications}
                onClose={handleNotificationClose}
                onClick={handleNotificationClose}
                PaperProps={{
                  elevation: 0,
                  sx: {
                    overflow: 'visible',
                    filter: 'drop-shadow(0px 2px 8px rgba(0,0,0,0.15))',
                    mt: 1.5,
                    width: { xs: '90vw', sm: 380 }, 
                    maxHeight: 450,
                    '&:before': { 
                      content: '""', display: 'block', position: 'absolute', top: 0, right: 14, width: 10, height: 10, bgcolor: 'background.paper', transform: 'translateY(-50%) rotate(45deg)', zIndex: 0,
                    },
                  },
                }}
                transformOrigin={{ horizontal: 'right', vertical: 'top' }}
                anchorOrigin={{ horizontal: 'right', vertical: 'bottom' }}
              >
                {/* 🔹 HEADER WITH CLEAR ALL BUTTON */}
                <Box sx={{ p: 2, pb: 1, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <Box>
                        <Typography variant="subtitle1" fontWeight="bold">Security Alerts</Typography>
                        <Typography variant="caption" color="text.secondary">
                            {spoofLogs.length} Suspicious Activities
                        </Typography>
                    </Box>
                    {spoofLogs.length > 0 && (
                        <Button 
                            size="small" 
                            color="error" 
                            startIcon={<DeleteSweep />} 
                            onClick={handleClearAll}
                            sx={{ fontSize: '0.75rem', textTransform: 'none' }}
                        >
                            Clear All
                        </Button>
                    )}
                </Box>
                <Divider />

                {/* LIST OF LOGS */}
                {spoofLogs.length === 0 ? (
                    <Box sx={{ p: 4, textAlign: 'center', opacity: 0.6 }}>
                        <Typography variant="body2">No alerts for today.</Typography>
                    </Box>
                ) : (
                    <Box sx={{ maxHeight: 350, overflowY: 'auto' }}>
                        {spoofLogs.map((log) => (
                            <MenuItem 
                                key={log.id} 
                                sx={{ py: 1.5, px: 2, display: 'flex', alignItems: 'flex-start', gap: 2, borderBottom: '1px solid #f3f4f6' }}
                            >
                                {/* Left: Icon */}
                                <Avatar sx={{ bgcolor: alpha(theme.palette.error.main, 0.1), color: 'error.main', width: 32, height: 32, mt: 0.5 }}>
                                    <WarningAmberRounded fontSize="small" />
                                </Avatar>

                                {/* Middle: Text Info */}
                                <Box sx={{ flexGrow: 1 }}>
                                    <Stack direction="row" justifyContent="space-between" alignItems="center">
                                        <Typography variant="subtitle2" fontWeight="600">
                                            {log.employee_name}
                                        </Typography>
                                        <Chip 
                                            label="SPOOF" 
                                            size="small" 
                                            color="error" 
                                            variant="outlined"
                                            sx={{ height: 18, fontSize: '0.60rem', fontWeight: 'bold' }} 
                                        />
                                    </Stack>
                                    
                                    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
                                        Action: {log.action || "Unknown"}
                                    </Typography>
                                    
                                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, mt: 0.5 }}>
                                        <AccessTime sx={{ fontSize: 12, color: 'text.secondary' }} />
                                        <Typography variant="caption" color="text.secondary">
                                            {new Date(log.timestamp).toLocaleTimeString()}
                                        </Typography>
                                    </Box>
                                </Box>

                                {/* 🔹 Right: Delete Button */}
                                <Tooltip title="Remove Notification">
                                    <IconButton 
                                        size="small" 
                                        onClick={(e) => handleDeleteOne(e, log.id)}
                                        sx={{ 
                                            color: 'text.secondary', 
                                            '&:hover': { color: 'error.main', bgcolor: alpha(theme.palette.error.main, 0.1) } 
                                        }}
                                    >
                                        <DeleteOutline fontSize="small" />
                                    </IconButton>
                                </Tooltip>
                            </MenuItem>
                        ))}
                    </Box>
                )}
              </Menu>

            </Stack>
          </Toolbar>
        </AppBar>

        {/* ... (SIDEBAR & MAIN CONTENT REMAIN UNCHANGED) ... */}
        
        {/* Sidebar */}
        <Box component="nav" sx={{ width: { md: SIDEBAR_WIDTH }, flexShrink: { md: 0 } }}>
          <Drawer variant="temporary" open={mobileOpen} onClose={handleDrawerToggle} ModalProps={{ keepMounted: true }} sx={{ display: { xs: 'block', md: 'none' }, '& .MuiDrawer-paper': { width: SIDEBAR_WIDTH, border: 'none' } }}>
            {drawerContent}
          </Drawer>
          <Drawer variant="permanent" open sx={{ display: { xs: 'none', md: 'block' }, '& .MuiDrawer-paper': { width: SIDEBAR_WIDTH, borderRight: '1px solid', borderColor: 'divider' } }}>
            {drawerContent}
          </Drawer>
        </Box>

        {/* Main */}
        <Box component="main" sx={{ flexGrow: 1, p: { xs: 2, md: 4 }, width: { xs: '100%', md: `calc(100% - ${SIDEBAR_WIDTH}px)` }, marginTop: { xs: `${APPBAR_HEIGHT_MOBILE}px`, md: `${APPBAR_HEIGHT_DESKTOP}px` }, bgcolor: 'background.default', overflowX: 'hidden' }}>
          <Container maxWidth="xl" sx={{ p: 0 }}>
            <Box sx={{ animation: 'fadeIn 0.4s ease-out' }}>
              {activeTab === 'live' && (
                <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: '1fr 400px' }, gap: 3 }}>
                  <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
                    <CameraFeeds />
                  </Box>
                  <Box sx={{ width: { xs: '100%', lg: '400px' }, minWidth: 0 }}>
                    <AttendancePanel />
                  </Box>
                </Box>
              )}
              {activeTab === 'reports' && (<AttendanceModal />)}
              {activeTab === 'export' && (<ExportPanel />)}
              {activeTab === 'register' && (<RegistrationPanel />)}
            </Box>
          </Container>
        </Box>
      </Box>
    </ThemeProvider>
  );
}

export default App;