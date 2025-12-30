import React, { useRef, useEffect, useState } from "react";

import {
  Box,
  Button,
  Typography,
  Card,
  CardContent,
  Stack,
  Snackbar,
  Alert,
  CircularProgress,
  Chip,
  Fade,
  Tabs,
  Tab,
  Switch,
  FormControlLabel
} from "@mui/material";

import {
  CheckCircle,
  ExitToApp,
  Videocam,
  VideocamOff,
  Error,
  WifiOff,
  Info,
  Circle,
  CenterFocusWeak,
  TouchApp,
  MotionPhotosAuto,
  FreeBreakfast,
  Commute,Security
} from "@mui/icons-material";

import axios from "axios";

const QUOTES = {
  neutral: [
    "Scanning for personality...",
    "Have you tried turning it off and on again?",
    "Resting face detected.",
    "Awaiting input (and coffee)."
  ],
  happy: [
    "Access Granted! Looking sharp.",
    "That smile could power the server.",
    "HR approves this expression.",
    "Keep shining, you star!"
  ],
  sad: [
    "Error 404: Happiness not found.",
    "I'll pretend I didn't see that frown.",
    "Cheer up! It's almost 5 PM (somewhere).",
    "Sending virtual hug..."
  ],
  angry: [
    "Who hurt you?",
    "Calm down, it's just a time clock.",
    "Warning: High pressure detected.",
    "Deep breaths. In... Out..."
  ],
  surprised: [
    "Did you see a bug in production?",
    "Whoa! Easy there.",
    "Yes, I really work this fast."
  ],
  disgusted: [
    "Did someone microwave fish?",
    "I judge code, not faces. Usually.",
    "Not impressed?"
  ]
};

const lerp = (start, end, factor) => start + (end - start) * factor;

const CameraFeed = () => {

  const videoRef = useRef(null);
  const overlayRef = useRef(null);
  const captureRef = useRef(null);

  const [recognizedName, setRecognizedName] = useState("");

  const [status, setStatus] = useState(null);
  const [cameraOn, setCameraOn] = useState(true);
  const [processing, setProcessing] = useState(false);
  const [openSnackbar, setOpenSnackbar] = useState(false);

  const [tabValue, setTabValue] = useState(0);
  const [autoMode, setAutoMode] = useState(false);

  const trackingData = useRef({
    x: 0, y: 0, w: 0, h: 0,
    targetX: 0, targetY: 0, targetW: 0, targetH: 0,
    alpha: 0,
    label: "",
    color: "#00E5FF",
    isDetected: false,
    lastUpdate: Date.now(),
    emotion: "Neutral",
    smileScore: 0,
    targetSmile: 0,
    currentQuote: "",
    lastQuoteUpdate: 0
  });

  const autoCheckLock = useRef(false);

  useEffect(() => {
    if (cameraOn) {
      navigator.mediaDevices
        .getUserMedia({ 
          video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: "user" }
        })
        .then((stream) => {
          if (videoRef.current) videoRef.current.srcObject = stream;
        })
        .catch((err) => console.error("Camera error:", err));
    } else {
      if (videoRef.current?.srcObject) {
        videoRef.current.srcObject.getTracks().forEach((t) => t.stop());
      }
    }
  }, [cameraOn]);


  useEffect(() => {
  if (!cameraOn) {
    const trk = trackingData.current;
    trk.isDetected = false;
    trk.alpha = 0;
    trk.label = "";
    trk.currentQuote = "";
    trk.smileScore = 0;
  }
}, [cameraOn]);

  useEffect(() => {
    if (!cameraOn) return;
    let isActive = true;
    let isRequestPending = false;
    const NETWORK_INTERVAL_MS = 60;

    const loopNetworkRequest = async () => {
      if (!isActive || isRequestPending || !videoRef.current || videoRef.current.readyState !== 4) {
        if (isActive) setTimeout(loopNetworkRequest, NETWORK_INTERVAL_MS);
        return;
      }

      isRequestPending = true;

      const video = videoRef.current;
      const capCanvas = document.createElement("canvas");
      capCanvas.width = video.videoWidth;
      capCanvas.height = video.videoHeight;
      const ctx = capCanvas.getContext("2d");
      ctx.drawImage(video, 0, 0, capCanvas.width, capCanvas.height);

      const trackingImage = capCanvas.toDataURL("image/jpeg", 0.5);

      try {
        const response = await axios.post("http://localhost:5000/live_feed", {
          image: trackingImage
        });

        const { face_found, box, emotion, smile_score } = response.data;
        const tracker = trackingData.current;

        if (face_found && box) {
          const [x, y, x2, y2] = box;
          tracker.targetX = x;
          tracker.targetY = y;
          tracker.targetW = x2 - x;
          tracker.targetH = y2 - y;

          if (emotion) tracker.emotion = emotion;
          if (smile_score !== undefined) tracker.targetSmile = smile_score;

          if (Date.now() - tracker.lastQuoteUpdate > 3500) {
            const safeEmo = emotion ? emotion.toLowerCase() : "neutral";
            const quoteList = QUOTES[safeEmo] || QUOTES.neutral;
            tracker.currentQuote = quoteList[Math.floor(Math.random() * quoteList.length)];
            tracker.lastQuoteUpdate = Date.now();
          }

          if (!autoCheckLock.current) {
            const safeEmotion = emotion ? emotion.toLowerCase() : "neutral";
            if (safeEmotion === "happy" || safeEmotion === "happiness") tracker.color = "#00E676";
            else if (safeEmotion === "angry" || safeEmotion === "anger") tracker.color = "#FF1744";
            else if (safeEmotion === "sad" || safeEmotion === "sadness") tracker.color = "#2979FF";
            else if (safeEmotion === "disgust") tracker.color = "#FF9100";
            else if (safeEmotion === "fear") tracker.color = "#D500F9";
            else tracker.color = "#00E5FF";
          }

          if (!tracker.isDetected) {
            tracker.label = "Identifying...";
            tracker.currentQuote = QUOTES.neutral[Math.floor(Math.random() * QUOTES.neutral.length)];
          }

          tracker.isDetected = true;
          tracker.lastUpdate = Date.now();

          if (autoMode && !autoCheckLock.current) {
            if (smile_score > 0.7) {
              autoCheckLock.current = true;
              const recognitionImage = capCanvas.toDataURL("image/jpeg", 0.9);
              performAutoCheckIn(recognitionImage);
            }
          }

        } else {
          tracker.targetSmile = 0;
          if (Date.now() - tracker.lastUpdate > 500) {
            tracker.isDetected = false;
            tracker.label = "";
          }
        }
      } catch (err) {
      } finally {
        isRequestPending = false;
        if (isActive) setTimeout(loopNetworkRequest, NETWORK_INTERVAL_MS);
      }
    };

    loopNetworkRequest();
    return () => { isActive = false; };
  }, [cameraOn, autoMode]);

  const performAutoCheckIn = async (imageData) => {
    const tracker = trackingData.current;
    try {
      tracker.color = "#FFD600";
      tracker.label = "Processing...";
      tracker.currentQuote = "Verifying Identity...";

      const response = await axios.post("http://localhost:5000/auto", { image: imageData });
      handleResponse(response.data);

    } catch (error) {
      tracker.color = "#FF1744";
      tracker.label = "Not Recognized";
    } finally {
      setTimeout(() => {
        autoCheckLock.current = false;
        if (!tracker.isDetected) tracker.color = "#00E5FF";
      }, 3000);
    }
  };

  const handleResponse = (data) => {
    const tracker = trackingData.current;
    let newColor = "#00E5FF";
    let statusText = "Verified";

    // 1. Handle Cooldown
    if (data.status === "cooldown_wait") {
      newColor = "#7C4DFF";
      statusText = data.message;
    } 
    // 2. Handle Duplicates
    else if (data.status === "already_done") {
      newColor = "#FF9100";
      statusText = "Done Today";
      setStatus({ text: data.message, severity: "warning", icon: <Info /> });
      setOpenSnackbar(true);
    }
    // 3. Handle Success (Synced)
    else if (data.status === "synced") {
      newColor = "#00E676";

      if (data.action === "checkin") statusText = "Checked In";
      else if (data.action === "checkout") statusText = "Checked Out";
      else if (data.action === "breakin") statusText = "On Break";
      else if (data.action === "breakout") statusText = "Back to Work";
      else if (data.action === "switch_remote") statusText = "Remote Mode";
      else statusText = "Action Synced";

      setStatus({ text: `${data.message} (${data.name})`, severity: "success", icon: <CheckCircle /> });
      setOpenSnackbar(true);
      setRecognizedName(data.name);
      tracker.currentQuote = `Welcome, ${data.name}!`;
    }
    // 4. Handle Offline
    else if (data.status === "offline") {
      newColor = "#FFAB00";
      statusText = "Saved Offline";
      setStatus({ text: "Internet down. Saved locally.", severity: "warning", icon: <WifiOff /> });
      setOpenSnackbar(true);
    }
    // 5. [MISSING PART FIXED] Handle Logic Errors (Order validation)
    else if (data.status === "error") {
      newColor = "#FF1744"; // Red
      statusText = "Action Failed";
      // Trigger the alert!
      setStatus({ text: data.message, severity: "error", icon: <Error /> });
      setOpenSnackbar(true);
    }
    // 6. [MISSING PART FIXED] Handle Spoofing
    else if (data.status === "spoofed") {
      newColor = "#D50000"; // Darker Red
      statusText = "Spoof Detected";
      // Trigger the alert!
      setStatus({ text: data.message, severity: "error", icon: <Security /> });
      setOpenSnackbar(true);
    }
    // 7. Unknown / No Face
    else {
      newColor = "#FF1744";
      statusText = "Unknown User";
      //You might want to suppress alerts for simple "unknown" frames in auto mode
      if (data.message && data.status !== "no_face") {
          setStatus({ text: data.message || "Face not recognized", severity: "error", icon: <Error /> });
          setOpenSnackbar(true);
      }
    }

    tracker.color = newColor;
    tracker.label = data.status === "cooldown_wait"
      ? statusText
      : data.name
      ? `${data.name} • ${statusText}`
      : statusText;
  };

  const handleManualAction = async (action) => {
    if (!captureRef.current || !videoRef.current) return;

    const canvas = captureRef.current;
    const video = videoRef.current;
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);

    const imageData = canvas.toDataURL("image/jpeg", 0.9);
    setProcessing(true);

    try {
      const response = await axios.post(`http://localhost:5000/${action}`, { image: imageData });
      handleResponse(response.data);
    } catch (e) {
      if (e.response && e.response.data) {
        handleResponse(e.response.data);
      } else {
        setStatus({ text: "Connection Error", severity: "error", icon: <Error /> });
        setOpenSnackbar(true);
      }
    }
    setProcessing(false);
  };

  useEffect(() => {
    const canvas = overlayRef.current;
    const ctx = canvas?.getContext("2d");

    // 🟢 FIX: Explicitly clear canvas and reset state when camera turns off
    if (!cameraOn) {
      if (canvas && ctx) {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
      }
      // Reset tracking flags so boxes don't "ghost" when turning back on
      trackingData.current.isDetected = false;
      trackingData.current.alpha = 0;
      trackingData.current.smileScore = 0;
      return; 
    }

    let animationId;

    const renderLoop = () => {
      if (!canvas || !videoRef.current) {
        animationId = requestAnimationFrame(renderLoop);
        return;
      }

      if (canvas.width !== videoRef.current.videoWidth) {
        canvas.width = videoRef.current.videoWidth;
        canvas.height = videoRef.current.videoHeight;
      }

      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const trk = trackingData.current;
      const smoothFactor = 0.2;

      if (trk.isDetected) {
        trk.x = lerp(trk.x, trk.targetX, smoothFactor);
        trk.y = lerp(trk.y, trk.targetY, smoothFactor);
        trk.w = lerp(trk.w, trk.targetW, smoothFactor);
        trk.h = lerp(trk.h, trk.targetH, smoothFactor);
        trk.smileScore = lerp(trk.smileScore, trk.targetSmile, 0.1);
        trk.alpha = lerp(trk.alpha, 1, 0.1);
      } else {
        trk.alpha = lerp(trk.alpha, 0, 0.1);
        trk.smileScore = lerp(trk.smileScore, 0, 0.2);
      }

      if (trk.alpha > 0.01) {
        ctx.globalAlpha = trk.alpha;
        drawProfessionalBox(ctx, trk);
        ctx.globalAlpha = 1.0;
      }

      animationId = requestAnimationFrame(renderLoop);
    };

    renderLoop();
    return () => cancelAnimationFrame(animationId);
  }, [cameraOn]);

  const drawProfessionalBox = (ctx, trk) => {
    const { x, y, w, h, color, label, emotion, smileScore, currentQuote } = trk;
    const lineLen = 25;
    const lineWidth = 3;

    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.shadowColor = color;
    ctx.shadowBlur = 0;

    ctx.beginPath(); ctx.moveTo(x, y + lineLen); ctx.lineTo(x, y); ctx.lineTo(x + lineLen, y); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x + w - lineLen, y); ctx.lineTo(x + w, y); ctx.lineTo(x + w, y + lineLen); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x + w, y + h - lineLen); ctx.lineTo(x + w, y + h); ctx.lineTo(x + w - lineLen, y + h); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(x + lineLen, y + h); ctx.lineTo(x, y + h); ctx.lineTo(x, y + h - lineLen); ctx.stroke();

    if (emotion) {
      const tagText = emotion.toUpperCase();
      ctx.font = "bold 12px 'Roboto Mono', monospace";
      const tagW = ctx.measureText(tagText).width + 20;
      ctx.fillStyle = color;
      ctx.fillRect(x, y - 25, tagW, 20);
      ctx.fillStyle = "#000";
      ctx.fillText(tagText, x + 10, y - 11);
    }

    if (label) {
      ctx.font = "bold 16px 'Inter', 'Roboto', sans-serif";
      const textWidth = ctx.measureText(label).width;
      const labelX = x + (w / 2) - (textWidth / 2) - 10;
      const labelY = y - 60;

      ctx.fillStyle = color;
      ctx.beginPath(); ctx.roundRect(labelX, labelY, textWidth + 20, 28, 6); ctx.fill();
      ctx.beginPath(); ctx.moveTo(x + w/2 - 6, labelY + 28); ctx.lineTo(x + w/2 + 6, labelY + 28); ctx.lineTo(x + w/2, labelY + 34); ctx.fill();

      ctx.fillStyle = "#000";
      ctx.fillText(label, labelX + 10, labelY + 19);
    }

    let bottomOffset = 25;
    if (currentQuote) {
      ctx.font = "600 14px 'Inter', sans-serif";
      const qW = ctx.measureText(currentQuote).width + 30;
      const qX = x + (w / 2) - (qW / 2);
      const qY = y + h + bottomOffset;

      ctx.fillStyle = "rgba(0,0,0,0.7)";
      ctx.beginPath(); ctx.roundRect(qX, qY - 16, qW, 26, 13); ctx.fill();
      ctx.fillStyle = "#fff";
      ctx.fillText(currentQuote, qX + 15, qY + 2);
      bottomOffset += 35;
    }

    if (autoMode) {
      const barW = w * 0.8;
      const barH = 6;
      const barX = x + (w - barW) / 2;
      const barY = y + h + bottomOffset;

      ctx.fillStyle = "rgba(255,255,255,0.2)";
      ctx.beginPath(); ctx.roundRect(barX, barY, barW, barH, 3); ctx.fill();

      const fillW = Math.max(0, Math.min(barW, barW * smileScore));
      ctx.fillStyle = color;
      ctx.shadowColor = color;
      ctx.shadowBlur = 10;
      ctx.beginPath(); ctx.roundRect(barX, barY, fillW, barH, 3); ctx.fill();
      ctx.shadowBlur = 0;

      if (smileScore < 0.7 && !autoCheckLock.current) {
        ctx.font = "10px 'Roboto Mono', monospace";
        ctx.fillStyle = "rgba(255,255,255,0.7)";
        const hint = "SMILE TO UNLOCK >>";
        const hintW = ctx.measureText(hint).width;
        ctx.fillText(hint, x + w / 2 - hintW / 2, barY + 18);
      }
    }
  };

  const handleTabChange = (event, newValue) => {
    setTabValue(newValue);

    if (newValue === 2) {
      setAutoMode(true);
    } else {
      setAutoMode(false);
      trackingData.current.color = "#00E5FF";
      trackingData.current.label = "";
    }
  };

  return (
    <Card
      elevation={6}
      sx={{
        borderRadius: 4,
        overflow: 'hidden',
        bgcolor: '#1e1e1e',
        color: 'white'
      }}
    >
        <Box
          sx={{ 
            p: 2,
            px: 3,
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            borderBottom: "1px solid #333",
            background: "linear-gradient(180deg, #252525 0%, #1e1e1e 100%)"
          }}
        >
            <Stack direction="row" alignItems="center" spacing={2}>
                <CenterFocusWeak sx={{ color: "#00E5FF", fontSize: 28 }} />
                <Box>
                    <Typography
                      variant="h6"
                      fontWeight={700}
                      sx={{ letterSpacing: 0.5, color: '#fff' }}
                    >
                      FACE ID
                    </Typography>

                    <Stack direction="row" alignItems="center" spacing={1}>
                        <Circle
                          sx={{
                            fontSize: 10,
                            color: cameraOn ? "#00E676" : "#757575"
                          }}
                        />
                        <Typography
                          variant="caption"
                          sx={{ color: 'grey.500', fontWeight: 600 }}
                        >
                          {cameraOn ? "SYSTEM ONLINE" : "SYSTEM OFFLINE"}
                        </Typography>
                    </Stack>
                </Box>
            </Stack>

            <Button 
                variant="outlined"
                color={cameraOn ? "error" : "success"}
                size="small"
                startIcon={cameraOn ? <VideocamOff /> : <Videocam />}
                onClick={() => setCameraOn(!cameraOn)}
                sx={{ borderRadius: 2, textTransform: 'none', fontWeight: 600 }}
            >
                {cameraOn ? "Stop Cam" : "Start Cam"}
            </Button>
        </Box>

        <CardContent sx={{ p: 0, bgcolor: "#000", position: "relative" }}>
            <Box
              sx={{ 
                position: "relative",
                width: "100%",
                display: "flex",
                justifyContent: "center",
                alignItems: "center",
                overflow: 'hidden',
                minHeight: { xs: '250px', md: '400px' },
                backgroundColor: '#000'
              }}
            >
                <Fade in={processing}>
                    <div
                      style={{
                        position: "absolute",
                        top: 0,
                        left: 0,
                        right: 0,
                        bottom: 0,
                        backgroundColor: "rgba(0,0,0,0.7)",
                        backdropFilter: "blur(4px)",
                        display: "flex",
                        flexDirection: "column",
                        alignItems: "center",
                        justifyContent: "center",
                        zIndex: 20
                      }}
                    >
                        <CircularProgress size={50} sx={{ color: "#00E5FF" }} />
                        <Typography
                          variant="button"
                          sx={{ mt: 2, color: "#fff", letterSpacing: 2 }}
                        >
                          Processing...
                        </Typography>
                    </div>
                </Fade>

                <video
                    ref={videoRef}
                    autoPlay
                    muted
                    playsInline
                    style={{ 
                        display: cameraOn ? "block" : "none",
                        width: "100%",
                        height: "100%",
                        objectFit: "cover"
                    }}
                />

                {!cameraOn && (
                    <Box
                      sx={{
                        color: "grey.700",
                        py: 10,
                        display: 'flex',
                        flexDirection: 'column',
                        alignItems: 'center'
                      }}
                    >
                        <VideocamOff sx={{ fontSize: 60, mb: 2 }} />
                        <Typography>Camera Feed Disabled</Typography>
                    </Box>
                )}

                <canvas
                    ref={overlayRef}
                    style={{ 
                        position: "absolute",
                        top: 0,
                        left: 0,
                        width: "100%",
                        height: "100%",
                        objectFit: "cover",
                        pointerEvents: "none"
                    }}
                />
            </Box>
        </CardContent>

        <Box sx={{ bgcolor: "#252525" }}>
            <Tabs
                value={tabValue}
                onChange={handleTabChange}
                variant="fullWidth"
                textColor="inherit"
                indicatorColor="primary"
                sx={{ 
                    borderBottom: '1px solid #333',
                    '& .MuiIndicator': { backgroundColor: '#00E5FF', height: 3 },
                    '& .MuiTab-root': { color: '#888', fontWeight: 600 },
                    '& .Mui-selected': { color: '#fff' }
                }}
            >
                <Tab icon={<TouchApp />} iconPosition="start" label="Manual Action" />
                <Tab icon={<FreeBreakfast />} iconPosition="start" label="Break Mode" />
                <Tab icon={<MotionPhotosAuto />} iconPosition="start" label="Smart Gate" />
            </Tabs>

            {tabValue === 0 && (
                <Stack spacing={2} sx={{ p: 3 }}>
                    <Stack direction="row" spacing={2}>
                        <Button
                          fullWidth
                          size="large"
                          variant="contained"
                          color="success"
                          startIcon={<CheckCircle />}
                          onClick={() => handleManualAction("checkin")}
                          disabled={!cameraOn}
                          sx={{ py: 1.5, fontSize: '1rem', fontWeight: 'bold', borderRadius: 2 }}
                        >
                          Check In
                        </Button>

                        <Button
                          fullWidth
                          size="large"
                          variant="contained"
                          color="error"
                          startIcon={<ExitToApp />}
                          onClick={() => handleManualAction("checkout")}
                          disabled={!cameraOn}
                          sx={{ py: 1.5, fontSize: '1rem', fontWeight: 'bold', borderRadius: 2 }}
                        >
                          Check Out
                        </Button>
                    </Stack>

                    <Button
                        fullWidth
                        size="large"
                        variant="outlined"
                        color="primary"
                        startIcon={<Commute />}
                        onClick={() => handleManualAction("switch_remote")}
                        disabled={!cameraOn}
                        sx={{
                          py: 1.5,
                          fontSize: '0.9rem',
                          fontWeight: 'bold',
                          borderRadius: 2,
                          borderStyle: 'dashed',
                          borderWidth: 2,
                          '&:hover': { borderWidth: 2 }
                        }}
                    >
                        Leaving Office (Continue from Home)
                    </Button>
                </Stack>
            )}

            {tabValue === 1 && (
                <Stack direction="row" spacing={2} sx={{ p: 3 }}>
                    <Button
                      fullWidth
                      size="large"
                      variant="contained"
                      color="warning"
                      startIcon={<FreeBreakfast />}
                      onClick={() => handleManualAction("breakin")}
                      disabled={!cameraOn}
                      sx={{ py: 1.5, fontSize: '1rem', fontWeight: 'bold', borderRadius: 2 }}
                    >
                      Start Break
                    </Button>

                    <Button
                      fullWidth
                      size="large"
                      variant="contained"
                      color="info"
                      startIcon={<CheckCircle />}
                      onClick={() => handleManualAction("breakout")}
                      disabled={!cameraOn}
                      sx={{ py: 1.5, fontSize: '1rem', fontWeight: 'bold', borderRadius: 2 }}
                    >
                      End Break
                    </Button>
                </Stack>
            )}

            {tabValue === 2 && (
                <Stack
                  direction="row"
                  alignItems="center"
                  justifyContent="space-between"
                  sx={{ p: 3, px: 4 }}
                >
                    <Box>
                        <Typography variant="subtitle1" fontWeight="bold" color="white">
                          Hands-Free Mode
                        </Typography>
                        <Typography variant="body2" color="grey.500">
                          System automatically detects and logs employees.
                        </Typography>
                    </Box>

                    <FormControlLabel
                        control={
                          <Switch
                            checked={autoMode}
                            onChange={(e) => setAutoMode(e.target.checked)}
                            color="secondary"
                            sx={{ transform: "scale(1.2)" }}
                          />
                        }
                        label={
                          <Chip
                            label={autoMode ? "ACTIVE" : "PAUSED"}
                            color={autoMode ? "success" : "default"}
                            size="small"
                            sx={{ fontWeight: 'bold', minWidth: 70 }}
                          />
                        }
                        labelPlacement="start"
                    />
                </Stack>
            )}
        </Box>

        <Snackbar
          open={openSnackbar}
          autoHideDuration={4000}
          onClose={() => setOpenSnackbar(false)}
          anchorOrigin={{ vertical: "top", horizontal: "center" }}
        >
            {status && (
                <Alert
                  severity={status.severity}
                  variant="filled"
                  icon={status.icon}
                  onClose={() => setOpenSnackbar(false)}
                  sx={{ width: '100%', borderRadius: 2, fontWeight: 500 }}
                >
                    {status.text}
                </Alert>
            )}
        </Snackbar>

        <canvas ref={captureRef} style={{ display: "none" }} />
    </Card>
  );
};

export default CameraFeed;
