import React, { useEffect, useRef, useState } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import { apiRequest, API_BASE, getAuthenticatedDownloadUrl } from '../api/client';
import { useAuth } from '../context/AuthContext';
import {
  PhoneCall,
  Heart,
  MapPin,
  Shield,
  Stethoscope,
  AlertTriangle,
  Clock,
  Phone,
  ShieldCheck,
  Mail,
  AlertCircle,
  Pill,
  Activity,
  FileText,
  UserPlus,
  LogIn,
  LogOut,
  ArrowRight,
  CheckCircle2,
  Smartphone,
  Calendar,
  User,
  UserCheck,
  Sparkles,
  X,
  Lock,
  Ambulance,
  Eye,
  EyeOff,
  Send,
  ExternalLink,
  Bot,
  Globe,
  ChevronDown,
  Check,
  Mic,
  MicOff,
  PhoneOff,
} from 'lucide-react';

import Button from '../components/ui/Button';
import { Card, CardHeader, CardTitle, CardSubtitle, CardContent, CardFooter } from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Alert from '../components/ui/Alert';
import Input from '../components/ui/Input';
import ProtectedImage from '../components/ui/ProtectedImage';
import { SkeletonEmergencyCard } from '../components/ui/Skeleton';

const TRANSLATIONS = {
  en: {
    heroTitle: 'HealthTag Emergency Details',
    beacon: 'HEALTHTAG EMERGENCY DETAILS',
    bloodGroup: 'BLOOD GROUP',
    allergies: 'KNOWN ALLERGIES (PATIENT OPT-IN)',
    conditions: 'CRITICAL CONDITIONS (PATIENT OPT-IN)',
    noneReported: 'None reported',
    primaryContactSub: 'TAP TO CALL FAMILY NOW',
    secondaryContactSub: 'BACKUP FAMILY CONTACT · TAP TO CALL',
    ambulanceSub: 'CALL FOR HELP',
    ambulanceTitle: 'Call Ambulance – 108',
    ambulanceNumber: 'Dial 108 (Toll-Free Dispatch)',
    nearestHospitalSub: 'FIND NEAREST HOSPITAL',
    nearestHospitalTitle: 'Directions to Nearest Hospital',
    liveGpsReady: 'Open Google Maps route from',
    openGoogleMaps: 'Open Google Maps for directions to a nearby hospital.',
    doctorLoginTitle: 'Verified Hospital Staff Login',
    confidential: 'Confidential',
  },
  hi: {
    heroTitle: 'हेल्थटैग आपातकालीन कार्ड',
    beacon: 'हेल्थटैग आपातकालीन कार्ड',
    bloodGroup: 'रक्त समूह',
    allergies: 'ज्ञात एलर्जी (मरीज़ द्वारा साझा)',
    conditions: 'गंभीर चिकित्सीय स्थितियां',
    noneReported: 'कोई रिपोर्ट नहीं',
    primaryContactSub: 'प्राथमिक आपातकालीन संपर्क • कॉल करें',
    secondaryContactSub: 'आपातकालीन संपर्क #2 • कॉल करें',
    ambulanceSub: 'राष्ट्रीय एम्बुलेंस सेवा',
    ambulanceTitle: 'एम्बुलेंस को कॉल करें',
    ambulanceNumber: '108 डायल करें (त्वरित आपातकालीन सेवा)',
    nearestHospitalSub: 'ट्रॉमा और आपातकालीन नेविगेशन',
    nearestHospitalTitle: 'निकटतम अस्पताल खोजें (1-टैप)',
    liveGpsReady: 'लाइव जीपीएस स्थान',
    openGoogleMaps: 'गूगल मैप्स में अस्पताल खोजें',
    doctorLoginTitle: 'सत्यापित अस्पताल / डॉक्टर लॉगिन',
    confidential: 'गोपनीय',
  },
  kn: {
    heroTitle: 'ಹೆಲ್ತ್‌ಟ್ಯಾಗ್ ತುರ್ತು ಕಾರ್ಡ್',
    beacon: 'ಹೆಲ್ತ್‌ಟ್ಯಾಗ್ ತುರ್ತು ಕಾರ್ಡ್',
    bloodGroup: 'ರಕ್ತದ ಗುಂಪು',
    allergies: 'ತಿಳಿದಿರುವ ಅಲರ್ಜಿಗಳು',
    conditions: 'ಗಂಭೀರ ಆರೋಗ್ಯ ಪರಿಸ್ಥಿತಿಗಳು',
    noneReported: 'ಯಾವುದೂ ವರದಿಯಾಗಿಲ್ಲ',
    primaryContactSub: 'ಪ್ರಾಥಮಿಕ ತುರ್ತು ಸಂಪರ್ಕ • ಕರೆ ಮಾಡಲು ಟ್ಯಾಪ್ ಮಾಡಿ',
    secondaryContactSub: 'ತುರ್ತು ಸಂಪರ್ಕ #2 • ಕರೆ ಮಾಡಲು ಟ್ಯಾಪ್ ಮಾಡಿ',
    ambulanceSub: 'ರಾಷ್ಟ್ರೀಯ ಆಂಬ್ಯುಲೆನ್ಸ್ ಸೇವೆ',
    ambulanceTitle: 'ಆಂಬ್ಯುಲೆನ್ಸ್‌ಗೆ ಕರೆ ಮಾಡಿ',
    ambulanceNumber: '108 ಡಯಲ್ ಮಾಡಿ (ಉಚಿತ ತಕ್ಷಣದ ರವಾನೆ)',
    nearestHospitalSub: 'ತುರ್ತು ಚಿಕಿತ್ಸಾ ಮಾರ್ಗ',
    nearestHospitalTitle: 'ಹತ್ತಿರದ ಆಸ್ಪತ್ರೆಗೆ ನ್ಯಾವಿಗೇಟ್ ಮಾಡಿ (1-ಟ್ಯಾಪ್)',
    liveGpsReady: 'ಲೈವ್ ಜಿಪಿಎಸ್ ಸ್ಥಳ',
    openGoogleMaps: 'ಗೂಗಲ್ ಮ್ಯಾಪ್ಸ್ ಆಸ್ಪತ್ರೆ ಶೋಧಕ',
    doctorLoginTitle: 'ದೃಢೀಕೃತ ಆಸ್ಪತ್ರೆ ಸಿಬ್ಬಂದಿ ಲಾಗಿನ್',
    confidential: 'ಗೌಪ್ಯ',
  },
  ta: {
    heroTitle: 'ஹெல்த்டேக் அவசர அட்டை',
    beacon: 'ஹெல்த்டேக் அவசர அட்டை',
    bloodGroup: 'இரத்த வகை',
    allergies: 'அறியப்பட்ட ஒவ்வாமைகள்',
    conditions: 'முக்கிய மருத்துவ நிலைகள்',
    noneReported: 'எதுவும் இல்லை',
    primaryContactSub: 'முதன்மை அவசர தொடர்பு • அழைக்க தட்டவும்',
    secondaryContactSub: 'அவசர தொடர்பு #2 • அழைக்க தட்டவும்',
    ambulanceSub: 'தேசிய ஆம்புலன்ஸ் சேவை',
    ambulanceTitle: 'ஆம்புலன்ஸை அழைக்கவும்',
    ambulanceNumber: '108 ஐ டயல் செய்யவும் (இலவச உடனடி சேவை)',
    nearestHospitalSub: 'அவசர சிகிச்சை வழிகாட்டுதல்',
    nearestHospitalTitle: 'அருகிலுள்ள மருத்துவமனைக்கு செல்லவும் (1-தட்டு)',
    liveGpsReady: 'நேரடி ஜிபிஎஸ் இடம்',
    openGoogleMaps: 'கூகிள் வரைபடத்தில் மருத்துவமனையைத் திறக்கவும்',
    doctorLoginTitle: 'சரிபார்க்கப்பட்ட மருத்துவர் உள்நுழைவு',
    confidential: 'இரகசியமானது',
  },
  te: {
    heroTitle: 'హెల్త్‌ట్యాగ్ అత్యవసర కార్డు',
    beacon: 'హెల్త్‌ట్యాగ్ అత్యవసర కార్డు',
    bloodGroup: 'రక్త వర్గం',
    allergies: 'తెలిసిన అలర్జీలు',
    conditions: 'క్లిష్టమైన వైద్య పరిస్థితులు',
    noneReported: 'ఏమీ నమోదు కాలేదు',
    primaryContactSub: 'ప్రాథమిక అత్యవసర పరిచయం • కాల్ చేయడానికి నొక్కండి',
    secondaryContactSub: 'అత్యవసర పరిచయం #2 • కాల్ చేయడానికి నొక్కండి',
    ambulanceSub: 'జాతీయ అంబులెన్స్ సేవ',
    ambulanceTitle: 'అంబులెన్స్‌కు కాల్ చేయండి',
    ambulanceNumber: '108 కి డయల్ చేయండి (ఉచిత తక్షణ సేవ)',
    nearestHospitalSub: 'అత్యవసర ఆసుపత్రి మార్గం',
    nearestHospitalTitle: 'సమీప ఆసుపత్రికి నావిగేట్ చేయండి (1-ట్యాప్)',
    liveGpsReady: 'ప్రత్యక్ష GPS స్థానం',
    openGoogleMaps: 'గూగుల్ మ్యాప్స్ ఆసుపత్రి శోధన',
    doctorLoginTitle: 'ధృవీకరించబడిన ఆసుపత్రి సిಬ್ಬంది లాగిన్',
    confidential: 'రహస్యమైనది',
  },
};

function maskPhoneNumber(phone) {
  if (!phone) return '';
  const trimmed = phone.trim();
  if (trimmed.length <= 4) return trimmed;
  const last4 = trimmed.slice(-4);
  const prefixMatch = trimmed.match(/^(\+\d{1,3}\s?)/);
  const prefix = prefixMatch ? prefixMatch[0] : '';
  return `${prefix}•••••• ${last4}`;
}

function parseProxyPhone(phone) {
  if (!phone || !phone.includes(',,')) return null;
  const [virtualNumber, pinRaw] = phone.split(',,');
  const pin = (pinRaw || '').replace(/#/g, '').trim();
  if (!virtualNumber || !pin) return null;
  return { virtualNumber: virtualNumber.trim(), pin };
}

export default function PublicTagPage() {
  const { token } = useParams();
  const navigate = useNavigate();
  const { user, isAuthenticated, isVerifiedDoctor, login, logout } = useAuth();

  // Public data state (never contains patient name or contact names)
  const [patient, setPatient] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [isTagPaused, setIsTagPaused] = useState(false);
  const [showPlainPhone1, setShowPlainPhone1] = useState(false);
  const [showPlainPhone2, setShowPlainPhone2] = useState(false);
  const [pinRequired, setPinRequired] = useState(false);
  const [patientPinInput, setPatientPinInput] = useState('');
  const [pinError, setPinError] = useState(null);
  const [pinLoading, setPinLoading] = useState(false);
  const [sessionTimeRemaining, setSessionTimeRemaining] = useState(null);
  const [gpsCoords, setGpsCoords] = useState(null);
  const [gpsLoading, setGpsLoading] = useState(false);
  const [gpsError, setGpsError] = useState(null);
  const [gpsSentNotice, setGpsSentNotice] = useState(null);
  const [callerPhone, setCallerPhone] = useState('');
  const [callbackIndex, setCallbackIndex] = useState(0);
  const [callbackStatus, setCallbackStatus] = useState(null);
  const [callbackError, setCallbackError] = useState(null);
  const [callbackLoading, setCallbackLoading] = useState(false);
  const [voicePhase, setVoicePhase] = useState('idle'); // idle | connecting | ringing | connected
  const [voiceContactIdx, setVoiceContactIdx] = useState(null);
  const [voiceMuted, setVoiceMuted] = useState(false);
  const [voiceStatus, setVoiceStatus] = useState(null);
  const [voiceError, setVoiceError] = useState(null);
  const voiceDeviceRef = useRef(null);
  const voiceCallRef = useRef(null);

  useEffect(() => {
    return () => {
      try {
        voiceCallRef.current?.disconnect();
        voiceDeviceRef.current?.destroy();
      } catch {
        // ignore cleanup errors on unmount
      }
    };
  }, []);

  const endBrowserCall = () => {
    try {
      voiceCallRef.current?.disconnect();
    } catch {
      // ignore disconnect error
    }
    voiceCallRef.current = null;
    setVoicePhase('idle');
    setVoiceContactIdx(null);
    setVoiceMuted(false);
    setVoiceStatus(null);
  };

  const toggleBrowserMute = () => {
    const call = voiceCallRef.current;
    if (!call) return;
    const nextMuted = !voiceMuted;
    call.mute(nextMuted);
    setVoiceMuted(nextMuted);
  };

  const startBrowserMaskedCall = async (idx, title, proxy) => {
    if (!proxy?.pin) return;
    setVoiceError(null);
    setCallbackError(null);

    if (voicePhase !== 'idle' && voiceContactIdx === idx) {
      endBrowserCall();
      return;
    }
    if (voiceCallRef.current) {
      endBrowserCall();
    }

    setVoiceContactIdx(idx);
    setVoicePhase('connecting');
    setVoiceStatus(`Connecting over internet via ${proxy.virtualNumber}...`);

    try {
      const [tokenRes, sdk] = await Promise.all([
        fetch(`${API_BASE}/public/${token}/voice-token/`),
        import('@twilio/voice-sdk'),
      ]);
      const tokenData = await tokenRes.json().catch(() => ({}));
      if (!tokenRes.ok || !tokenData.token) {
        throw new Error(tokenData.detail || 'Could not authorize browser voice call.');
      }

      const { Device } = sdk;
      let device = voiceDeviceRef.current;
      if (!device) {
        device = new Device(tokenData.token, { closeProtection: true });
        device.on('error', (err) => {
          setVoiceError(err?.message || 'Browser voice connection error.');
          setVoicePhase('idle');
          setVoiceContactIdx(null);
        });
        voiceDeviceRef.current = device;
      } else {
        device.updateToken(tokenData.token);
      }

      const call = await device.connect({ params: { PinCode: proxy.pin } });
      voiceCallRef.current = call;

      const clearCall = (endedMsg) => {
        if (voiceCallRef.current === call) {
          voiceCallRef.current = null;
          setVoicePhase('idle');
          setVoiceContactIdx(null);
          setVoiceMuted(false);
          setVoiceStatus(endedMsg || null);
        }
      };

      call.on('ringing', () => {
        setVoicePhase('ringing');
        setVoiceStatus(`Ringing ${title} (showing ${proxy.virtualNumber})...`);
      });
      call.on('accept', () => {
        setVoicePhase('connected');
        setVoiceStatus(`Connected to ${title} via ${proxy.virtualNumber}`);
      });
      call.on('disconnect', () => clearCall('Call ended.'));
      call.on('cancel', () => clearCall('Call cancelled.'));
      call.on('error', (err) => {
        clearCall(null);
        setVoiceError(
          err?.message || 'Internet call failed. Allow microphone access or use Connect Bridge below.',
        );
      });
    } catch (err) {
      setVoicePhase('idle');
      setVoiceContactIdx(null);
      setVoiceStatus(null);
      setVoiceError(
        err?.message || 'Could not start internet call. Allow microphone access or use Connect Bridge below.',
      );
    }
  };

  // Feature 2: Multi-Language Vernacular Switch (default: English, via compact top-right badge)
  const [selectedLang, setSelectedLang] = useState('en');
  const [langMenuOpen, setLangMenuOpen] = useState(false);
  const langMenuRef = useRef(null);
  const t = TRANSLATIONS[selectedLang] || TRANSLATIONS.en;

  useEffect(() => {
    if (!langMenuOpen) return undefined;
    const onDocClick = (e) => {
      if (langMenuRef.current && !langMenuRef.current.contains(e.target)) {
        setLangMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, [langMenuOpen]);

  const getFreshGps = () => {
    return new Promise((resolve) => {
      if (gpsCoords) return resolve(gpsCoords);
      if (!navigator.geolocation) return resolve(null);
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const coords = {
            latitude: pos.coords.latitude,
            longitude: pos.coords.longitude,
          };
          setGpsCoords(coords);
          resolve(coords);
        },
        () => resolve(null),
        { enableHighAccuracy: true, timeout: 6000, maximumAge: 60000 }
      );
    });
  };

  // Protected verified-user state (loaded from GET /api/tags/<token>/profile/)
  const [protectedProfile, setProtectedProfile] = useState(null);
  const [chartLoading, setChartLoading] = useState(false);
  const [protectedError, setProtectedError] = useState(null);

  // Identity confirmation state (doctor only)
  const [identityConfirmed, setIdentityConfirmed] = useState(false);
  const [confirmingLoading, setConfirmingLoading] = useState(false);

  // Web NFC scan state
  const [nfcScanning, setNfcScanning] = useState(false);
  const [nfcNotice, setNfcNotice] = useState(null);

  // Doctor inline authentication state
  const [activeTab, setActiveTab] = useState('login'); // 'login' | 'signup'
  const [loginForm, setLoginForm] = useState({ username: '', password: '' });
  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState(null);
  const [unverifiedNotice, setUnverifiedNotice] = useState(false);

  // Doctor signup state
  const [signupForm, setSignupForm] = useState({
    first_name: '',
    last_name: '',
    username: '',
    email: '',
    password: '',
    license_no: '',
  });
  const [signupLoading, setSignupLoading] = useState(false);
  const [signupSuccess, setSignupSuccess] = useState(null);
  const [signupError, setSignupError] = useState(null);

  // Manage generic page title & robots noindex on /t/ routes (never leak names in <title> or <meta>)
  useEffect(() => {
    const prevTitle = document.title;
    document.title = 'HealthTag Emergency Details';

    let robotsMeta = document.querySelector('meta[name="robots"]');
    const createdRobots = !robotsMeta;
    const prevRobots = robotsMeta ? robotsMeta.getAttribute('content') : null;
    if (!robotsMeta) {
      robotsMeta = document.createElement('meta');
      robotsMeta.setAttribute('name', 'robots');
      document.head.appendChild(robotsMeta);
    }
    robotsMeta.setAttribute('content', 'noindex, nofollow');

    return () => {
      document.title = prevTitle;
      if (createdRobots && robotsMeta.parentNode) {
        robotsMeta.parentNode.removeChild(robotsMeta);
      } else if (robotsMeta && prevRobots !== null) {
        robotsMeta.setAttribute('content', prevRobots);
      }
    };
  }, [token]);

  // 1. Initial Data Fetch
  useEffect(() => {
    let isMounted = true;

    async function loadData() {
      setLoading(true);
      setError(null);
      setProtectedError(null);
      setProtectedProfile(null);

      // Always fetch anonymous public card first (enforces server-side field whitelist)
      let publicLoaded = false;
      try {
        const res = await apiRequest(`/public/${token}/`);
        if (!isMounted) return;

        if (res.status === 404) {
          setError('Invalid or revoked HealthTag. This tag has been deactivated or does not exist.');
          setLoading(false);
          return;
        } else if (res.status === 403) {
          const errData = await res.json().catch(() => ({}));
          if (errData.is_paused) {
            setIsTagPaused(true);
          } else {
            setError(errData.detail || 'Access restricted.');
          }
          setLoading(false);
          return;
        } else if (res.status === 429) {
          setError('Rate limit reached (emergency protection). Please wait a few seconds and refresh.');
          setLoading(false);
          return;
        } else if (!res.ok) {
          setError('Unable to load emergency medical profile. Please check your data connection.');
          setLoading(false);
          return;
        } else {
          const data = await res.json();
          setPatient(data);
          setLoading(false);
          publicLoaded = true;
        }
      } catch {
        if (isMounted) setError('Network connection error. Check connectivity.');
        setLoading(false);
        return;
      }

      // If user has an active session, fetch role-scoped protected profile separately
      if (publicLoaded && isAuthenticated) {
        setChartLoading(true);
        try {
          const coords = await getFreshGps();
          const locQuery = coords ? `?lat=${coords.latitude}&lng=${coords.longitude}` : '';
          const profRes = await apiRequest(`/tags/${token}/profile/${locQuery}`);
          if (!isMounted) return;
          if (profRes.ok) {
            const profData = await profRes.json();
            setProtectedProfile(profData);
            setPinRequired(false);
            if (profData.role === 'doctor') {
              setIdentityConfirmed(Boolean(profData.identity_confirmed));
              setSessionTimeRemaining(profData.session_duration_seconds || 1800);
              if (coords) {
                apiRequest(`/tags/${token}/doctor-location/`, {
                  method: 'POST',
                  body: JSON.stringify(coords),
                }).catch(() => {});
              }
            }
          } else if (profRes.status === 403) {
            const err = await profRes.json().catch(() => ({}));
            if (err.pin_required) {
              setPinRequired(true);
            } else {
              setProtectedError(err.detail || 'Account verification or authorization is required to view patient identity.');
            }
          } else if (profRes.status === 401) {
            await logout();
          }
        } catch {
          if (isMounted) setProtectedError('Unable to load verified user profile.');
        } finally {
          if (isMounted) setChartLoading(false);
        }
      }

      if (isMounted) setLoading(false);
    }

    if (token) {
      loadData();
    }

    return () => {
      isMounted = false;
    };
  }, [token, isAuthenticated]);

  useEffect(() => {
    if (sessionTimeRemaining === null || sessionTimeRemaining <= 0) return;
    const interval = setInterval(() => {
      setSessionTimeRemaining((prev) => {
        if (prev <= 1) {
          clearInterval(interval);
          setProtectedProfile(null);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(interval);
  }, [sessionTimeRemaining]);

  const requestGps = () => {
    if (!navigator.geolocation) {
      setGpsError('Geolocation is not supported by this browser.');
      return;
    }
    setGpsLoading(true);
    setGpsError(null);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const coords = {
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
        };
        setGpsCoords(coords);
        setGpsLoading(false);
        if (token) {
          apiRequest(`/public/${token}/location/`, {
            method: 'POST',
            body: JSON.stringify(coords),
          }).catch(() => {});
        }
      },
      (err) => {
        setGpsLoading(false);
        let msg = 'Location access denied or unavailable.';
        if (err.code === 1) msg = 'Location permission denied by browser.';
        else if (err.code === 2) msg = 'Position unavailable.';
        else if (err.code === 3) msg = 'Location request timed out.';
        setGpsError(msg);
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
    );
  };

  useEffect(() => {
    requestGps();
  }, [token]);

  const handleShareGps = (channel) => {
    const contact = patient?.emergency_contacts?.[0];
    if (!contact?.phone) return;
    const phoneDigits = contact.phone.replace(/\D/g, '');
    const cleanSms = contact.phone.replace(/[^\d+]/g, '');

    const mapsUrl = gpsCoords
      ? `https://maps.google.com/?q=${gpsCoords.latitude},${gpsCoords.longitude}`
      : window.location.href;

    const alertText = `EMERGENCY ALERT: This HealthTag was scanned. Patient may need immediate assistance.\n\n📍 Live GPS Location:\n${mapsUrl}\n\n🏥 Emergency Medical Card:\n${window.location.href}`;

    if (channel === 'whatsapp') {
      window.open(`https://wa.me/${phoneDigits}?text=${encodeURIComponent(alertText)}`, '_blank');
      setGpsSentNotice('Opening WhatsApp with pre-filled live location...');
    } else if (channel === 'sms') {
      const isApple = /iPad|iPhone|iPod|Macintosh/.test(navigator.userAgent) && !window.MSStream;
      const delim = isApple ? '&' : '?';
      window.location.href = `sms:${cleanSms}${delim}body=${encodeURIComponent(alertText)}`;
      setGpsSentNotice('Opening SMS app with pre-filled live location...');
    }
    setTimeout(() => setGpsSentNotice(null), 5000);
  };

  const handleUnlockWithPin = async (e) => {
    e.preventDefault();
    if (!patientPinInput) return;
    setPinLoading(true);
    setPinError(null);
    try {
      const res = await apiRequest(`/tags/${token}/profile/?pin=${encodeURIComponent(patientPinInput)}`);
      if (res.ok) {
        const data = await res.json();
        setProtectedProfile(data);
        setPinRequired(false);
        setPatientPinInput('');
        if (data.role === 'doctor') {
          setSessionTimeRemaining(data.session_duration_seconds || 1800);
        }
      } else {
        const err = await res.json().catch(() => ({}));
        setPinError(err.detail || 'Incorrect 4-digit PIN. Try again or perform break-glass.');
      }
    } catch {
      setPinError('Network error verifying PIN.');
    } finally {
      setPinLoading(false);
    }
  };

  const handleBreakGlassSubmit = async (reason) => {
    try {
      const res = await apiRequest(`/records/${token}/break-glass/`, {
        method: 'POST',
        body: JSON.stringify({ reason }),
      });
      if (res.ok) {
        const data = await res.json();
        setProtectedProfile({ ...data, role: 'doctor' });
        setPinRequired(false);
        setSessionTimeRemaining(1800);
      } else {
        const err = await res.json().catch(() => ({}));
        alert(err.detail || 'Break-glass override failed.');
      }
    } catch {
      alert('Network error submitting emergency break-glass override.');
    }
  };

  // Fetch protected profile on demand (after inline login)
  const fetchProtectedProfile = async (overrideCoords) => {
    setChartLoading(true);
    setProtectedError(null);
    const coords = overrideCoords || (await getFreshGps());
    const locQuery = coords ? `?lat=${coords.latitude}&lng=${coords.longitude}` : '';
    try {
      const res = await apiRequest(`/tags/${token}/profile/${locQuery}`);
      if (res.ok) {
        const profData = await res.json();
        setProtectedProfile(profData);
        setPinRequired(false);
        if (profData.role === 'doctor') {
          setIdentityConfirmed(Boolean(profData.identity_confirmed));
          setSessionTimeRemaining(profData.session_duration_seconds || 1800);
          if (coords) {
            apiRequest(`/tags/${token}/doctor-location/`, {
              method: 'POST',
              body: JSON.stringify(coords),
            }).catch(() => {});
          }
        }
      } else if (res.status === 403) {
        const err = await res.json().catch(() => ({}));
        if (err.pin_required) {
          setPinRequired(true);
        } else {
          setProtectedError(err.detail || 'Account verification required.');
        }
      }
    } catch {
      setProtectedError('Network error loading protected identity details.');
    } finally {
      setChartLoading(false);
    }
  };

  // Confirm patient physical identity
  const handleConfirmIdentity = async () => {
    setConfirmingLoading(true);
    try {
      const res = await apiRequest(`/records/${token}/confirm-identity/`, {
        method: 'POST',
      });
      if (res.ok) {
        setIdentityConfirmed(true);
      } else {
        const err = await res.json().catch(() => ({}));
        alert(err.detail || 'Failed to verify identity.');
      }
    } catch {
      alert('Network error confirming patient identity.');
    } finally {
      setConfirmingLoading(false);
    }
  };

  // Web NFC scan via NDEFReader
  const handleWebNfcScan = async () => {
    if (!('NDEFReader' in window)) {
      alert(
        'Web NFC requires Google Chrome on Android with NFC enabled. On standard mobile devices, tapping the physical tag directly opens this link.'
      );
      return;
    }
    try {
      setNfcScanning(true);
      setNfcNotice('Ready: Tap NFC tag against the back of your phone...');
      const ndef = new window.NDEFReader();
      await ndef.scan();
      ndef.onreading = (event) => {
        const decoder = new TextDecoder();
        for (const record of event.message.records) {
          if (record.recordType === 'url') {
            const url = decoder.decode(record.data);
            const match = url.match(/\/t\/([^/?#]+)/);
            if (match && match[1]) {
              window.location.href = `/t/${match[1]}`;
              return;
            }
          }
        }
      };
    } catch {
      setNfcScanning(false);
      setNfcNotice('NFC scan cancelled or permission was denied.');
    }
  };

  // Doctor Inline Login
  const handleDoctorLogin = async (e) => {
    e.preventDefault();
    setLoginError(null);
    setUnverifiedNotice(false);
    setLoginLoading(true);

    try {
      // Step 1: Check doctor credentials via face auth endpoint
      const docRes = await apiRequest('/doctor/login/', {
        method: 'POST',
        body: JSON.stringify({ doctor_id: loginForm.username, password: loginForm.password }),
      });
      const docData = await docRes.json();

      if (docRes.ok) {
        sessionStorage.setItem('face_pending_token', docData.pending_token);
        sessionStorage.setItem('face_doctor_name', `${docData.first_name} ${docData.last_name}`);
        if (docData.challenge_nonce) {
          sessionStorage.setItem('face_challenge_nonce', docData.challenge_nonce);
        }
        if (docData.challenge_type || docData.challenge) {
          sessionStorage.setItem('face_challenge', docData.challenge_type || docData.challenge);
        }
        if (docData.challenge_prompt) {
          sessionStorage.setItem('face_challenge_prompt', docData.challenge_prompt);
        }
        sessionStorage.setItem('doctor_redirect_after_login', `/t/${token}`);

        if (!docData.face_enrolled) {
          // Initial setup: enroll face
          navigate('/doctor-face-enroll');
        } else {
          // Subsequent visits: verify face
          navigate('/doctor-face-verify');
        }
        return;
      }

      if (docRes.status === 403) {
        if (docData.detail && docData.detail.includes('locked')) {
          setLoginError(docData.detail);
          setLoginLoading(false);
          return;
        }
        if (docData.detail && docData.detail.includes('verification')) {
          setUnverifiedNotice(true);
          setLoginLoading(false);
          return;
        }
      }
      if (docRes.status === 401) {
        setLoginError('Invalid physician credentials.');
        setLoginLoading(false);
        return;
      }
    } catch {
      // Fallback
    }

    try {
      const loggedUser = await login(loginForm.username, loginForm.password);
      if (loggedUser.role === 'doctor') {
        if (!loggedUser.is_verified) {
          setUnverifiedNotice(true);
        } else {
          await fetchProtectedProfile();
        }
      } else {
        setLoginError('Authenticated account does not hold doctor credentials.');
      }
    } catch (err) {
      setLoginError(err.message || 'Login failed. Verify physician credentials.');
    } finally {
      setLoginLoading(false);
    }
  };

  // Doctor Inline Registration
  const handleDoctorSignup = async (e) => {
    e.preventDefault();
    setSignupError(null);
    setSignupSuccess(null);
    setSignupLoading(true);

    try {
      const payload = {
        role: 'doctor',
        first_name: signupForm.first_name,
        last_name: signupForm.last_name,
        username: signupForm.username,
        email: signupForm.email,
        password: signupForm.password,
        license_no: signupForm.license_no,
      };

      const res = await apiRequest('/auth/register/', {
        method: 'POST',
        body: JSON.stringify(payload),
      });

      const data = await res.json();
      if (!res.ok) {
        const messages = Object.entries(data)
          .map(([key, val]) => `${key}: ${Array.isArray(val) ? val.join(' ') : val}`)
          .join('\n');
        throw new Error(messages || 'Doctor registration failed.');
      }

      setSignupSuccess(
        'Doctor registration submitted! Your medical license is pending administrative verification before full records can be viewed.'
      );
      setSignupForm({
        first_name: '',
        last_name: '',
        username: '',
        email: '',
        password: '',
        license_no: '',
      });
      setActiveTab('login');
    } catch (err) {
      setSignupError(err.message);
    } finally {
      setSignupLoading(false);
    }
  };

  const handleDoctorLogout = async () => {
    await logout();
    setProtectedProfile(null);
    setProtectedError(null);
    setLoginForm({ username: '', password: '' });
  };

  const fillQuickDoctor = (u, p) => {
    setLoginForm({ username: u, password: p });
  };

  // Loading State with Emergency Skeleton
  if (loading) {
    return (
      <main className="emergency-screen" role="main">
        <div className="emergency-screen__container">
          <SkeletonEmergencyCard />
        </div>
      </main>
    );
  }

  // Error / Revoked / Invalid Tag State (reveals zero patient information)
  if (error) {
    return (
      <main className="emergency-screen" role="main">
        <div className="emergency-screen__container">
          <Card variant="emergency" className="emergency-error-card">
            <CardContent>
              <div className="emergency-error-card__icon-wrap">
                <AlertTriangle size={36} className="text-emergency" aria-hidden="true" />
              </div>
              <h1 className="emergency-error-card__title">Invalid or Revoked HealthTag</h1>
              <p className="emergency-error-card__text">{error}</p>

              <div className="emergency-error-card__actions">
                <Button
                  variant="primary"
                  size="md"
                  icon={Smartphone}
                  onClick={handleWebNfcScan}
                >
                  Scan Alternative NFC Tag
                </Button>
                <Link to="/" className="ui-btn ui-btn--secondary ui-btn--md">
                  Return to Home
                </Link>
              </div>
            </CardContent>
          </Card>
        </div>
      </main>
    );
  }

  // Patient-Controlled Privacy Freeze / Paused State
  if (isTagPaused) {
    return (
      <main className="emergency-screen" role="main">
        <div className="emergency-screen__container">
          <Card variant="emergency" className="emergency-error-card" style={{ borderColor: 'var(--color-primary, #0284c7)' }}>
            <CardContent>
              <div className="emergency-error-card__icon-wrap" style={{ backgroundColor: 'var(--color-bg-subtle, #f0f9ff)', color: 'var(--color-primary, #0284c7)' }}>
                <ShieldCheck size={36} aria-hidden="true" />
              </div>
              <h1 className="emergency-error-card__title">Emergency Card Temporarily Paused</h1>
              <p className="emergency-error-card__text">
                The owner of this HealthTag has paused public emergency card access for personal privacy.
                No clinical or personal details are displayed.
              </p>

              <div style={{ margin: 'var(--space-4) 0', width: '100%', maxWidth: '360px' }}>
                <a
                  href="tel:108"
                  className="emergency-call-btn emergency-call-btn--ambulance"
                  id="emergency-call-ambulance-paused-btn"
                  aria-label="Call emergency ambulance services 108"
                >
                  <div className="emergency-call-btn__icon-wrap">
                    <Ambulance size={26} aria-hidden="true" />
                  </div>
                  <div className="emergency-call-btn__content">
                    <span className="emergency-call-btn__subtitle">NATIONAL AMBULANCE SERVICE</span>
                    <strong className="emergency-call-btn__title">Call Ambulance 108</strong>
                    <span className="emergency-call-btn__number">Immediate Toll-Free Dispatch</span>
                  </div>
                </a>
              </div>

              <div className="emergency-error-card__actions">
                <Link to="/" className="ui-btn ui-btn--secondary ui-btn--md">
                  Return to Home
                </Link>
                <Link to="/login" className="ui-btn ui-btn--outline ui-btn--md">
                  <LogIn size={16} aria-hidden="true" style={{ marginRight: '6px' }} />
                  Verified Hospital Staff Login
                </Link>
              </div>
            </CardContent>
          </Card>
        </div>
      </main>
    );
  }

  if (!patient) return null;

  // Public card contacts contain strictly relation + phone (never contact names or patient name)
  const publicContacts = Array.isArray(patient.emergency_contacts) ? patient.emergency_contacts.slice(0, 2) : [];
  const primaryContact = publicContacts[0] || null;
  const secondaryContact = publicContacts[1] || null;

  const fullChart = protectedProfile?.role === 'doctor' ? protectedProfile : null;
  const records = fullChart?.medical_records || [];
  const latestRecord = records[0] || null;

  return (
    <main className="emergency-screen" role="main" style={{ backgroundColor: '#F1F5F9' }}>
      <div className="emergency-screen__container">
        {/* ─────────────────────────────────────────────────────────────
            SECTION 1: ANONYMIZED PUBLIC EMERGENCY CARD (NO LOGIN REQUIRED)
            Strictly NO patient name and NO contact names.
            Shows ONLY: blood group, up to 2 relation+phone contacts with
            tap-to-call, plus allergies/conditions ONLY if patient opted in.
           ───────────────────────────────────────────────────────────── */}
        <section
          className="emergency-hero"
          aria-label="HealthTag Emergency Details"
          style={{
            position: 'relative',
            backgroundColor: '#FFFFFF',
            border: '1px solid #CBD5E1',
            boxShadow: '0 2px 6px rgba(15, 23, 42, 0.06)',
            color: '#334155',
          }}
        >
          {/* Compact Language Switcher Pill on Top-Right Side (Default: EN) */}
          <div ref={langMenuRef} style={{ position: 'absolute', top: '12px', right: '12px', zIndex: 20 }}>
            <button
              type="button"
              aria-label="Choose language"
              aria-expanded={langMenuOpen}
              onClick={() => setLangMenuOpen((open) => !open)}
              style={{
                height: '32px',
                padding: '0 10px',
                borderRadius: '999px',
                border: '1px solid var(--color-border, #cbd5e1)',
                background: 'var(--color-bg-surface, #ffffff)',
                color: 'var(--color-text-primary, #334155)',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '5px',
                fontSize: '12px',
                fontWeight: 700,
                cursor: 'pointer',
                boxShadow: '0 1px 3px rgba(15, 23, 42, 0.08)',
              }}
            >
              <Globe size={14} aria-hidden="true" />
              <span>{({ en: 'EN', hi: 'हिं', kn: 'ಕ', ta: 'த', te: 'ते' }[selectedLang] || 'EN')}</span>
              <ChevronDown size={13} aria-hidden="true" />
            </button>

            {langMenuOpen && (
              <div
                role="menu"
                aria-label="Language options"
                style={{
                  position: 'absolute',
                  top: '42px',
                  right: 0,
                  minWidth: '150px',
                  background: 'var(--color-bg-surface, #ffffff)',
                  border: '1px solid var(--color-border, #e2e8f0)',
                  borderRadius: '10px',
                  boxShadow: '0 8px 24px rgba(15, 23, 42, 0.14)',
                  padding: '6px',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '2px',
                }}
              >
                {[
                  { code: 'en', label: 'English' },
                  { code: 'hi', label: 'हिन्दी' },
                  { code: 'kn', label: 'ಕನ್ನಡ' },
                  { code: 'ta', label: 'தமிழ்' },
                  { code: 'te', label: 'తెలుగు' },
                ].map((lang) => {
                  const isActive = selectedLang === lang.code;
                  return (
                    <button
                      key={lang.code}
                      type="button"
                      role="menuitemradio"
                      aria-checked={isActive}
                      onClick={() => {
                        setSelectedLang(lang.code);
                        setLangMenuOpen(false);
                      }}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: '8px',
                        width: '100%',
                        padding: '8px 10px',
                        borderRadius: '6px',
                        border: 'none',
                        background: isActive ? 'var(--color-primary-light, #e0f2fe)' : 'transparent',
                        color: isActive ? 'var(--color-primary, #0369a1)' : 'var(--color-text-primary, #334155)',
                        fontWeight: isActive ? 700 : 500,
                        fontSize: '13px',
                        cursor: 'pointer',
                        textAlign: 'left',
                      }}
                    >
                      <span>{lang.label}</span>
                      {isActive && <Check size={14} aria-hidden="true" />}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          <h1 className="emergency-hero__patient-name" style={{ marginTop: '20px' }}>
            {t.heroTitle}
          </h1>

          {/* Masked Person Name (e.g. A*****e J*****n) helps strangers identify the patient when calling family */}
          {patient.masked_name && (
            <div className="emergency-hero__masked-name-wrapper">
              <div className="emergency-hero__masked-name">
                <User size={16} className="text-primary" aria-hidden="true" />
                <span>Person: <strong>{patient.masked_name}</strong></span>
              </div>
            </div>
          )}

          {/* Critical Blood Group Vitals Card — displayed only when verified with matching proof or Confidential */}
          {patient.blood_group && (
            <div className="emergency-hero__vitals-grid" style={{ display: 'flex', justifyContent: 'center', marginBottom: 'var(--space-4)' }}>
              <div className="vital-box vital-box--blood" style={{ maxWidth: '320px', width: '100%' }}>
                <span className="vital-box__label">{t.bloodGroup}</span>
                <div className="vital-box__blood-badge">
                  <Heart size={22} className="vital-box__blood-icon" aria-hidden="true" />
                  <span className="vital-box__blood-value">
                    {patient.blood_group === 'Confidential' ? t.confidential : patient.blood_group}
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Opt-In Emergency Clinical Alerts (only rendered when server returns them) */}
          {(patient.allergies !== undefined || patient.conditions !== undefined) && (
            <div style={{ display: 'grid', gap: 'var(--space-3)', marginBottom: 'var(--space-4)' }}>
              {patient.allergies !== undefined && (
                <Alert variant="danger" title={t.allergies}>
                  {patient.allergies === 'None reported' ? t.noneReported : patient.allergies}
                </Alert>
              )}
              {patient.conditions !== undefined && (
                <Alert variant="warning" title={t.conditions}>
                  {patient.conditions === 'None reported' ? t.noneReported : patient.conditions}
                </Alert>
              )}
            </div>
          )}
        </section>

        {/* ─────────────────────────────────────────────────────────────
            STEP 1: CALL FOR HELP (AMBULANCE & FAMILY)
           ───────────────────────────────────────────────────────────── */}
        <div
          style={{
            backgroundColor: '#FFFFFF',
            border: '1px solid #CBD5E1',
            borderRadius: '14px',
            padding: '16px',
            textAlign: 'left',
            boxShadow: '0 2px 6px rgba(15, 23, 42, 0.06)',
          }}
        >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
              <strong style={{ fontSize: '13px', letterSpacing: '0.5px', color: '#334155' }}>
                {t.ambulanceSub}
              </strong>
              <PhoneCall size={17} style={{ color: '#DC2626' }} aria-hidden="true" />
            </div>

            <a
              href="tel:108"
              id="emergency-call-ambulance-btn"
              aria-label={t.ambulanceTitle}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '10px',
                width: '100%',
                minHeight: '52px',
                padding: '12px 16px',
                borderRadius: '10px',
                backgroundColor: '#DC2626',
                color: '#FFFFFF',
                fontWeight: 700,
                fontSize: '16px',
                textDecoration: 'none',
                boxShadow: '0 4px 12px rgba(220, 38, 38, 0.22)',
              }}
            >
              <Ambulance size={22} aria-hidden="true" />
              <span>{t.ambulanceTitle}</span>
            </a>

            {!primaryContact && (
              <Alert variant="warning" className="emergency-no-contact-alert" style={{ marginTop: '12px' }}>
                No emergency contact number configured on this HealthTag.
              </Alert>
            )}

            {[
              primaryContact && {
                id: 'emergency-call-contact-btn',
                title: 'Call Primary Contact',
                contact: primaryContact,
                showPlain: showPlainPhone1,
                togglePlain: () => setShowPlainPhone1((v) => !v),
              },
              secondaryContact && {
                id: 'emergency-call-secondary-btn',
                title: 'Call Backup Contact',
                contact: secondaryContact,
                showPlain: showPlainPhone2,
                togglePlain: () => setShowPlainPhone2((v) => !v),
              },
            ]
              .filter(Boolean)
              .map((row, idx) => {
                const proxy = parseProxyPhone(row.contact.phone);
                const dialHref = `tel:${proxy ? proxy.virtualNumber : row.contact.phone}`;
                const displayPhone = proxy
                  ? `${proxy.virtualNumber} · Internet Call (₹0 SIM)`
                  : row.showPlain
                    ? row.contact.phone
                    : maskPhoneNumber(row.contact.phone);

                if (proxy) {
                  const isThisCall = voiceContactIdx === idx && voicePhase !== 'idle';
                  const callPillLabel = isThisCall
                    ? voicePhase === 'connected'
                      ? 'Connected'
                      : voicePhase === 'ringing'
                        ? 'Ringing...'
                        : 'Connecting...'
                    : 'Call';
                  return (
                    <div
                      key={row.id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: '10px',
                        padding: '14px 4px',
                        marginTop: idx === 0 ? '8px' : 0,
                        borderTop: idx > 0 ? '1px solid #E2E8F0' : 'none',
                        color: '#334155',
                      }}
                    >
                      <button
                        type="button"
                        id={row.id}
                        onClick={() => startBrowserMaskedCall(idx, row.title, proxy)}
                        aria-label={`Call emergency contact (${row.contact.relation}) over internet via ${proxy.virtualNumber}`}
                        style={{
                          flex: 1,
                          minWidth: 0,
                          display: 'flex',
                          alignItems: 'center',
                          gap: '12px',
                          background: 'none',
                          border: 'none',
                          padding: 0,
                          textAlign: 'left',
                          cursor: 'pointer',
                          color: '#334155',
                        }}
                      >
                        <div
                          style={{
                            width: '36px',
                            height: '36px',
                            borderRadius: '10px',
                            backgroundColor: isThisCall ? '#DCFCE7' : '#F1F5F9',
                            color: isThisCall ? '#15803D' : '#334155',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            flexShrink: 0,
                          }}
                        >
                          <Phone size={17} aria-hidden="true" />
                        </div>
                        <div style={{ minWidth: 0 }}>
                          <div style={{ fontWeight: 700, fontSize: '15px', color: '#334155', lineHeight: 1.25 }}>
                            {row.title}
                          </div>
                          <div style={{ fontSize: '13px', color: '#334155', opacity: 0.8, marginTop: '2px' }}>
                            {row.contact.relation}
                            {row.contact.masked_name ? ` · ${row.contact.masked_name}` : ''}
                            {' · '}
                            {displayPhone}
                          </div>
                        </div>
                      </button>

                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
                        <a
                          href={dialHref}
                          title={`Open dial pad with ${proxy.virtualNumber}`}
                          style={{
                            backgroundColor: '#F8FAFC',
                            border: '1px solid #CBD5E1',
                            borderRadius: '999px',
                            padding: '5px 10px',
                            color: '#475569',
                            fontSize: '11px',
                            fontWeight: 600,
                            textDecoration: 'none',
                          }}
                        >
                          Dial Pad
                        </a>
                        <button
                          type="button"
                          onClick={() => startBrowserMaskedCall(idx, row.title, proxy)}
                          style={{
                            backgroundColor: isThisCall ? '#16A34A' : '#0284C7',
                            border: 'none',
                            borderRadius: '999px',
                            padding: '6px 13px',
                            color: '#FFFFFF',
                            fontSize: '12px',
                            fontWeight: 700,
                            cursor: 'pointer',
                          }}
                        >
                          {callPillLabel}
                        </button>
                      </div>
                    </div>
                  );
                }

                return (
                <a
                  key={row.id}
                  href={dialHref}
                  id={row.id}
                  aria-label={`Call emergency contact (${row.contact.relation}) via ${row.contact.phone}`}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '12px',
                    padding: '14px 4px',
                    marginTop: idx === 0 ? '8px' : 0,
                    borderTop: idx > 0 ? '1px solid #E2E8F0' : 'none',
                    textDecoration: 'none',
                    color: '#334155',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px', minWidth: 0 }}>
                    <div
                      style={{
                        width: '36px',
                        height: '36px',
                        borderRadius: '10px',
                        backgroundColor: '#F1F5F9',
                        color: '#334155',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        flexShrink: 0,
                      }}
                    >
                      <Phone size={17} aria-hidden="true" />
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontWeight: 700, fontSize: '15px', color: '#334155', lineHeight: 1.25 }}>
                        {row.title}
                      </div>
                      <div style={{ fontSize: '13px', color: '#334155', opacity: 0.8, marginTop: '2px' }}>
                        {row.contact.relation}
                        {row.contact.masked_name ? ` · ${row.contact.masked_name}` : ''}
                        {' · '}
                        {displayPhone}
                      </div>
                    </div>
                  </div>

                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        row.togglePlain();
                      }}
                      title={row.showPlain ? 'Hide full number' : 'Show full number'}
                      aria-label={row.showPlain ? 'Hide number' : 'Show full number'}
                      style={{
                        backgroundColor: '#F1F5F9',
                        border: '1px solid #CBD5E1',
                        borderRadius: '999px',
                        cursor: 'pointer',
                        padding: '5px 10px',
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '4px',
                        color: '#334155',
                        fontSize: '12px',
                        fontWeight: 600,
                      }}
                    >
                      {row.showPlain ? <EyeOff size={13} /> : <Eye size={13} />}
                      <span>{row.showPlain ? 'Hide' : 'Show No.'}</span>
                    </button>
                    <span
                      style={{
                        backgroundColor: '#F1F5F9',
                        border: '1px solid #CBD5E1',
                        borderRadius: '999px',
                        padding: '5px 12px',
                        color: '#334155',
                        fontSize: '12px',
                        fontWeight: 700,
                      }}
                    >
                      Call
                    </span>
                  </div>
                </a>
                );
              })}

            {(voicePhase !== 'idle' || voiceStatus || voiceError) && (
              <div
                style={{
                  marginTop: '10px',
                  padding: '10px 12px',
                  borderRadius: '10px',
                  backgroundColor: voiceError ? '#FEF2F2' : '#ECFDF5',
                  border: `1px solid ${voiceError ? '#FECACA' : '#A7F3D0'}`,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '10px',
                  flexWrap: 'wrap',
                }}
              >
                <div style={{ fontSize: '12px', fontWeight: 600, color: voiceError ? '#B91C1C' : '#065F46' }}>
                  {voiceError || voiceStatus}
                </div>
                {voicePhase !== 'idle' && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                    <button
                      type="button"
                      onClick={toggleBrowserMute}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '4px',
                        padding: '5px 10px',
                        borderRadius: '999px',
                        border: '1px solid #A7F3D0',
                        backgroundColor: '#FFFFFF',
                        color: '#065F46',
                        fontSize: '12px',
                        fontWeight: 600,
                        cursor: 'pointer',
                      }}
                    >
                      {voiceMuted ? <MicOff size={13} /> : <Mic size={13} />}
                      <span>{voiceMuted ? 'Unmute' : 'Mute'}</span>
                    </button>
                    <button
                      type="button"
                      onClick={endBrowserCall}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: '4px',
                        padding: '5px 10px',
                        borderRadius: '999px',
                        border: 'none',
                        backgroundColor: '#DC2626',
                        color: '#FFFFFF',
                        fontSize: '12px',
                        fontWeight: 700,
                        cursor: 'pointer',
                      }}
                    >
                      <PhoneOff size={13} />
                      <span>End</span>
                    </button>
                  </div>
                )}
              </div>
            )}

            {publicContacts.some((c) => Boolean(parseProxyPhone(c.phone))) && (
              <div
                style={{
                  marginTop: '10px',
                  padding: '12px',
                  borderRadius: '10px',
                  backgroundColor: '#F8FAFC',
                  border: '1px solid #E2E8F0',
                }}
              >
                <div style={{ fontSize: '12px', fontWeight: 700, color: '#334155', marginBottom: '6px' }}>
                  No international dialing? Request a free masked callback
                </div>
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    setCallbackError(null);
                    setCallbackStatus(null);
                    if (!callerPhone.trim()) {
                      setCallbackError('Enter your phone number to receive the bridge call.');
                      return;
                    }
                    setCallbackLoading(true);
                    try {
                      const res = await fetch(`${API_BASE}/public/${token}/masked-call/`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ caller_phone: callerPhone.trim(), contact_index: callbackIndex }),
                      });
                      const data = await res.json().catch(() => ({}));
                      if (!res.ok) {
                        setCallbackError(data.detail || 'Could not start masked callback.');
                      } else {
                        setCallbackStatus(`Calling you from ${data.virtual_number} — pick up to connect.`);
                      }
                    } catch {
                      setCallbackError('Network error while starting masked call.');
                    } finally {
                      setCallbackLoading(false);
                    }
                  }}
                  style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}
                >
                  <input
                    type="tel"
                    placeholder="Your phone (e.g. +9198...)"
                    value={callerPhone}
                    onChange={(e) => setCallerPhone(e.target.value)}
                    style={{
                      flex: '1 1 160px',
                      minHeight: '36px',
                      padding: '6px 10px',
                      borderRadius: '8px',
                      border: '1px solid #CBD5E1',
                      fontSize: '13px',
                    }}
                  />
                  {publicContacts.length > 1 && (
                    <select
                      value={callbackIndex}
                      onChange={(e) => setCallbackIndex(Number(e.target.value))}
                      style={{
                        minHeight: '36px',
                        padding: '6px 8px',
                        borderRadius: '8px',
                        border: '1px solid #CBD5E1',
                        fontSize: '13px',
                        backgroundColor: '#FFFFFF',
                      }}
                    >
                      {publicContacts.map((c, i) => (
                        <option key={i} value={i}>
                          {c.relation || `Contact ${i + 1}`}
                        </option>
                      ))}
                    </select>
                  )}
                  <button
                    type="submit"
                    disabled={callbackLoading}
                    style={{
                      minHeight: '36px',
                      padding: '6px 14px',
                      borderRadius: '8px',
                      border: 'none',
                      backgroundColor: '#0284C7',
                      color: '#FFFFFF',
                      fontSize: '13px',
                      fontWeight: 700,
                      cursor: callbackLoading ? 'wait' : 'pointer',
                    }}
                  >
                    {callbackLoading ? 'Connecting...' : 'Connect Bridge'}
                  </button>
                </form>
                {callbackStatus && (
                  <div style={{ marginTop: '6px', fontSize: '12px', color: '#047857', fontWeight: 600 }}>
                    {callbackStatus}
                  </div>
                )}
                {callbackError && (
                  <div style={{ marginTop: '6px', fontSize: '12px', color: '#B91C1C', fontWeight: 600 }}>
                    {callbackError}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* ─────────────────────────────────────────────────────────────
              STEP 2: SHARE LOCATION
             ───────────────────────────────────────────────────────────── */}
          <div
            className="emergency-location-dispatch-card"
            style={{
              backgroundColor: '#FFFFFF',
              border: '1px solid #CBD5E1',
              borderRadius: '14px',
              padding: '16px',
              textAlign: 'left',
              boxShadow: '0 2px 6px rgba(15, 23, 42, 0.06)',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap', marginBottom: '6px' }}>
              <strong style={{ fontSize: '13px', letterSpacing: '0.5px', color: '#334155' }}>
                SHARE LOCATION
              </strong>
              <div style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                <span
                  style={{
                    backgroundColor: '#F1F5F9',
                    color: '#334155',
                    borderRadius: '999px',
                    padding: '3px 9px',
                    fontSize: '11.5px',
                    fontWeight: 600,
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '4px',
                  }}
                >
                  {gpsCoords ? (
                    <>
                      <CheckCircle2 size={12} style={{ color: '#0284C7' }} aria-hidden="true" />
                      <span>GPS Ready ({gpsCoords.latitude.toFixed(4)}, {gpsCoords.longitude.toFixed(4)})</span>
                    </>
                  ) : gpsLoading ? (
                    <>
                      <Clock size={12} style={{ color: '#0284C7' }} aria-hidden="true" />
                      <span>Finding GPS...</span>
                    </>
                  ) : (
                    <span>GPS Ready</span>
                  )}
                </span>
                <MapPin size={17} style={{ color: '#0284C7' }} aria-hidden="true" />
              </div>
            </div>

            <p style={{ fontSize: '13px', color: '#334155', opacity: 0.85, margin: '0 0 12px 0', lineHeight: 1.4 }}>
              Share the patient&apos;s live location with{' '}
              <strong>
                {primaryContact ? `${primaryContact.relation}${primaryContact.masked_name ? ` · ${primaryContact.masked_name}` : ''}` : 'family'}
              </strong>.
            </p>

            {primaryContact ? (
              <>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px' }}>
                  <button
                    type="button"
                    onClick={() => handleShareGps('whatsapp')}
                    style={{
                      backgroundColor: '#F1F5F9',
                      border: '1px solid #E2E8F0',
                      borderRadius: '10px',
                      padding: '12px 10px',
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: '6px',
                      color: '#334155',
                      fontWeight: 700,
                      fontSize: '14px',
                    }}
                  >
                    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
                      <path
                        fill="#25D366"
                        d="M12 2a9.9 9.9 0 0 0-8.5 15l-1.3 4.8 4.9-1.3A9.9 9.9 0 1 0 12 2z"
                      />
                      <path
                        fill="#FFFFFF"
                        d="M17.2 14.4c-.3-.1-1.6-.8-1.9-.9s-.4-.1-.6.1-.7.9-.8 1-.3.2-.6.1a7.6 7.6 0 0 1-2.2-1.4 8.3 8.3 0 0 1-1.5-1.9c-.2-.3 0-.4.1-.6l.4-.5.3-.5c.1-.2 0-.3 0-.5s-.6-1.5-.9-2c-.2-.5-.4-.4-.6-.4h-.5c-.2 0-.5.1-.8.4s-1 1-1 2.4 1 2.8 1.2 3a11.3 11.3 0 0 0 4.4 3.9c.6.3 1.1.4 1.5.5.6.2 1.2.2 1.6.1.5-.1 1.6-.7 1.8-1.3s.2-1.2.2-1.3-.3-.2-.6-.4z"
                      />
                    </svg>
                    <span>WhatsApp</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => handleShareGps('sms')}
                    style={{
                      backgroundColor: '#F1F5F9',
                      border: '1px solid #E2E8F0',
                      borderRadius: '10px',
                      padding: '12px 10px',
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: '6px',
                      color: '#334155',
                      fontWeight: 700,
                      fontSize: '14px',
                    }}
                  >
                    <Send size={18} style={{ color: '#0284C7' }} aria-hidden="true" />
                    <span>SMS</span>
                  </button>
                </div>

                {gpsCoords && (
                  <a
                    href={`https://maps.google.com/?q=${gpsCoords.latitude},${gpsCoords.longitude}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    style={{
                      marginTop: '10px',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      gap: '8px',
                      width: '100%',
                      padding: '11px 14px',
                      backgroundColor: '#FFFFFF',
                      border: '1px solid #CBD5E1',
                      borderRadius: '10px',
                      textDecoration: 'none',
                      color: '#334155',
                      fontWeight: 700,
                      fontSize: '14px',
                    }}
                  >
                    <MapPin size={16} style={{ color: '#0284C7' }} aria-hidden="true" />
                    <span>See Patient&apos;s Location</span>
                  </a>
                )}
              </>
            ) : (
              <p style={{ fontSize: '12px', color: '#334155', opacity: 0.75, margin: 0 }}>
                No emergency contact registered for this tag.
              </p>
            )}

            {gpsSentNotice && (
              <div style={{ marginTop: '10px', display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', color: '#0284C7', fontWeight: 600 }}>
                <CheckCircle2 size={14} aria-hidden="true" />
                <span>{gpsSentNotice}</span>
              </div>
            )}

            {gpsError && !gpsCoords && (
              <div style={{ marginTop: '10px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '12px', color: '#DC2626' }}>
                <span>{gpsError}</span>
                <button
                  type="button"
                  onClick={requestGps}
                  style={{ background: 'none', border: 'none', textDecoration: 'underline', color: '#0284C7', cursor: 'pointer', fontWeight: 600, padding: 0 }}
                >
                  Retry GPS
                </button>
              </div>
            )}
          </div>

        {/* ─────────────────────────────────────────────────────────────
            STEP 3: FIND NEAREST HOSPITAL
           ───────────────────────────────────────────────────────────── */}
        <div
          style={{
            backgroundColor: '#FFFFFF',
            border: '1px solid #CBD5E1',
            borderRadius: '14px',
            padding: '16px',
            textAlign: 'left',
            boxShadow: '0 2px 6px rgba(15, 23, 42, 0.06)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
            <strong style={{ fontSize: '13px', letterSpacing: '0.5px', color: '#334155' }}>
              {t.nearestHospitalSub}
            </strong>
            <MapPin size={17} style={{ color: '#0284C7' }} aria-hidden="true" />
          </div>

          <p style={{ fontSize: '13px', color: '#334155', opacity: 0.85, margin: '0 0 12px 0', lineHeight: 1.4 }}>
            {gpsCoords ? `${t.liveGpsReady} (${gpsCoords.latitude.toFixed(4)}, ${gpsCoords.longitude.toFixed(4)})` : t.openGoogleMaps}
          </p>

          <a
            href={
              gpsCoords
                ? `https://www.google.com/maps/search/hospital+emergency/@${gpsCoords.latitude},${gpsCoords.longitude},14z`
                : 'https://www.google.com/maps/search/hospital+emergency/'
            }
            target="_blank"
            rel="noopener noreferrer"
            id="emergency-navigate-hospital-btn"
            aria-label={t.nearestHospitalTitle}
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              gap: '8px',
              width: '100%',
              padding: '12px 14px',
              backgroundColor: '#F1F5F9',
              border: '1px solid #CBD5E1',
              borderRadius: '10px',
              textDecoration: 'none',
              color: '#334155',
              fontWeight: 700,
              fontSize: '14px',
            }}
          >
            <MapPin size={17} style={{ color: '#0284C7' }} aria-hidden="true" />
            <span>{t.nearestHospitalTitle}</span>
          </a>
        </div>

        {/* Privacy Protection Banner */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '8px', padding: '12px 14px', backgroundColor: '#FFFFFF', borderRadius: '12px', border: '1px solid #CBD5E1', boxShadow: '0 1px 3px rgba(15, 23, 42, 0.04)', fontSize: '13px', color: '#334155' }}>
          <Lock size={16} style={{ color: '#0284C7', flexShrink: 0 }} aria-hidden="true" />
          <span><strong>Privacy-by-Design:</strong> Patient name, contact names, photo, DOB, address, ABHA ID, insurance, and full history are never public. Verified staff must sign in below.</span>
        </div>

        {/* ─────────────────────────────────────────────────────────────
            SECTION 2: PROTECTED IDENTITY & ROLE-SCOPED CLINICAL/BILLING PORTAL
            Requires authenticated & DB-approved account.
           ───────────────────────────────────────────────────────────── */}
        <section className="restricted-clinical-section" aria-label="Verified Personnel Access">
          <div className="restricted-divider">
            <span className="restricted-divider__badge">
              <Lock size={14} aria-hidden="true" /> PROTECTED IDENTITY &amp; RECORDS &bull; VERIFIED PERSONNEL ONLY
            </span>
          </div>

          {chartLoading ? (
            <Card variant="clinical">
              <CardContent>
                <p className="text-muted">Loading verified role-scoped patient profile...</p>
              </CardContent>
            </Card>
          ) : protectedError ? (
            <Card variant="restricted">
              <CardContent>
                <Alert variant="warning" title="Restricted Access">
                  {protectedError}
                </Alert>
                {isAuthenticated && (
                  <div style={{ marginTop: '12px' }}>
                    <Button variant="outline" size="sm" icon={LogOut} onClick={handleDoctorLogout}>
                      Sign Out
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          ) : pinRequired ? (
            <Card variant="emergency" style={{ border: '2px solid var(--color-primary, #0284c7)' }}>
              <CardContent>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '8px' }}>
                  <Lock size={20} className="text-primary" />
                  <h3 style={{ margin: 0 }}>Patient 4-Digit Access PIN Required</h3>
                </div>
                <p style={{ fontSize: '13px', color: 'var(--color-text-muted, #64748b)', marginBottom: '12px' }}>
                  This patient has protected their clinical history with a personal 4-digit PIN for routine checkups.
                  Please ask the patient for their PIN, or perform an Emergency Break-Glass Override if the patient is unresponsive.
                </p>
                {pinError && (
                  <Alert variant="danger" onClose={() => setPinError(null)} style={{ marginBottom: '12px' }}>
                    {pinError}
                  </Alert>
                )}
                <form onSubmit={handleUnlockWithPin} style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
                  <input
                    type="password"
                    maxLength={4}
                    value={patientPinInput}
                    onChange={(e) => setPatientPinInput(e.target.value.replace(/\D/g, ''))}
                    placeholder="Enter PIN"
                    className="ui-input"
                    style={{ width: '150px', letterSpacing: '4px', fontWeight: 700 }}
                  />
                  <Button type="submit" variant="primary" size="md" loading={pinLoading} icon={ShieldCheck}>
                    Unlock Record
                  </Button>
                  <Button
                    type="button"
                    variant="emergency"
                    size="md"
                    icon={AlertTriangle}
                    onClick={() => {
                      const reason = window.prompt("EMERGENCY BREAK-GLASS: Enter physician justification (e.g. Unresponsive trauma resuscitation):");
                      if (reason && reason.trim()) {
                        handleBreakGlassSubmit(reason.trim());
                      }
                    }}
                  >
                    Emergency Break-Glass
                  </Button>
                </form>
              </CardContent>
            </Card>
          ) : protectedProfile?.role === 'doctor' && fullChart ? (
            /* Authorized Doctor Clinical View */
            <Card variant="clinical" className="clinical-unlocked-card">
              <CardHeader className="clinical-unlocked-card__header">
                <div className="clinical-unlocked-card__auth-status">
                  <ShieldCheck size={22} className="text-success" aria-hidden="true" />
                  <div>
                    <h3 className="clinical-unlocked-card__title">Verified Clinical Access Active</h3>
                    <p className="clinical-unlocked-card__subtitle">
                      Viewing as <strong>Dr. {user?.last_name || user?.username}</strong>. Access is recorded in the audit log.
                    </p>
                    {sessionTimeRemaining !== null && (
                      <div style={{ marginTop: '4px' }}>
                        <Badge variant={sessionTimeRemaining < 300 ? "danger" : "primary"} size="sm" icon={Clock}>
                          Access Window: {Math.floor(sessionTimeRemaining / 60)}:{('0' + (sessionTimeRemaining % 60)).slice(-2)} remaining
                        </Badge>
                      </div>
                    )}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                  <Link to={`/doctor/patients/${token}`} className="ui-btn ui-btn--primary ui-btn--sm">
                    <Stethoscope size={14} aria-hidden="true" /> Open Doctor Dashboard
                  </Link>
                  <Button
                    variant="outline"
                    size="sm"
                    icon={LogOut}
                    onClick={handleDoctorLogout}
                  >
                    Exit Doctor View
                  </Button>
                </div>
              </CardHeader>

              <CardContent style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
                {/* ── 1. PATIENT IDENTITY PHYSICAL VERIFICATION (FIRST STEP) ── */}
                <div
                  className={`clinical-verification-box ${identityConfirmed ? 'clinical-verification-box--confirmed' : 'clinical-verification-box--pending'}`}
                  style={{ marginBottom: 'var(--space-4)' }}
                >
                  <div className="clinical-verification-box__header">
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                      {identityConfirmed ? (
                        <CheckCircle2 size={24} className="text-success" />
                      ) : (
                        <AlertTriangle size={24} style={{ color: '#d97706' }} />
                      )}
                      <div>
                        <h3 className="clinical-verification-box__title">
                          {identityConfirmed
                            ? 'Patient Physical Identity Confirmed'
                            : 'Step 1: Patient Identity Verification Required'}
                        </h3>
                        <p className="clinical-verification-box__desc">
                          {identityConfirmed
                            ? `Identity confirmed by Dr. ${user?.last_name || user?.username}. Verified match recorded in the immutable HIPAA audit log.`
                            : 'Attending physician must visually verify that the physical patient matches the official photo, physical markers, and appearance notes before reviewing full medical history.'}
                        </p>
                      </div>
                    </div>
                    <div>
                      {identityConfirmed ? (
                        <Badge variant="success" size="sm" icon={ShieldCheck}>IDENTITY VERIFIED</Badge>
                      ) : (
                        <Badge variant="warning" size="sm" icon={Clock}>ACTION REQUIRED</Badge>
                      )}
                    </div>
                  </div>

                  <div className="clinical-verification-box__body">
                    <div className="clinical-verification-box__photo-col">
                      <div className="clinical-verification-box__photo">
                        <ProtectedImage
                          src={fullChart.photo}
                          alt={fullChart.name || 'Patient'}
                          className="clinical-verification-box__img"
                        />
                      </div>
                      <span className="clinical-verification-box__photo-label">
                        <ShieldCheck size={12} /> Official NFC Photo
                      </span>
                    </div>

                    <div className="clinical-verification-box__info-col">
                      <div className="clinical-verification-box__headline">
                        <div>
                          <span className="clinical-eyebrow">LEGAL PATIENT NAME</span>
                          <h2 className="clinical-verification-box__name">
                            {fullChart.name || `${fullChart.first_name || ''} ${fullChart.last_name || ''}`.trim() || 'Patient Record'}
                          </h2>
                        </div>
                        <div className="clinical-blood-chip" title="Confirmed Blood Group">
                          <Heart size={16} fill="currentColor" />
                          <span>{fullChart.blood_group}</span>
                        </div>
                      </div>

                      <div className="clinical-verification-grid">
                        <div className="clinical-verification-item">
                          <span className="clinical-sublabel">DEMOGRAPHICS &amp; IDENTIFIERS</span>
                          <div style={{ fontWeight: 600, fontSize: '14px', color: 'var(--color-text, #0f172a)' }}>
                            {fullChart.gender || 'Unspecified'} &bull; {fullChart.dob ? `DOB: ${fullChart.dob}` : 'Age Unspecified'}
                          </div>
                          {fullChart.abha_id && (
                            <div style={{ fontSize: '12px', color: '#0369a1', marginTop: '2px', fontWeight: 600 }}>
                              ABHA: {fullChart.abha_id}
                            </div>
                          )}
                        </div>

                        <div className="clinical-verification-item">
                          <span className="clinical-sublabel">MOLES, SCARS &amp; PHYSICAL MARKS</span>
                          <div style={{ fontWeight: 600, fontSize: '14px', color: fullChart.identification_marks ? '#b45309' : '#64748b' }}>
                            {fullChart.identification_marks || 'No distinguishing marks or scars documented.'}
                          </div>
                        </div>

                        <div className="clinical-verification-item">
                          <span className="clinical-sublabel">VISUAL APPEARANCE &amp; BUILD DESCRIPTION</span>
                          <div style={{ fontWeight: 600, fontSize: '14px', color: 'var(--color-text-secondary, #334155)' }}>
                            {fullChart.appearance_notes || 'No physical appearance description documented.'}
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Doctor Confirmation Action Button (Full-width centered) */}
                  {!identityConfirmed ? (
                    <div className="clinical-verification-cta">
                      <Button
                        variant="success"
                        size="md"
                        icon={CheckCircle2}
                        loading={confirmingLoading}
                        onClick={handleConfirmIdentity}
                        style={{ width: '100%', justifyContent: 'center', fontWeight: 700, fontSize: '15px' }}
                      >
                        Confirm Physical Identity Matches NFC Record
                      </Button>
                      <span style={{ fontSize: '12px', color: '#64748b', display: 'block', marginTop: '6px', textAlign: 'center' }}>
                        Clicking confirms you have visually checked this patient. Access will be recorded in the audit trail.
                      </span>
                    </div>
                  ) : (
                    <div className="clinical-verified-banner" style={{ marginTop: '12px', justifyContent: 'center' }}>
                      <CheckCircle2 size={16} className="text-success" />
                      <span>Physical Identity Confirmed &bull; Full EHR Unlocked</span>
                    </div>
                  )}
                </div>

                {!identityConfirmed ? (
                  <div
                    className="clinical-records-locked-gate"
                    style={{
                      padding: '28px 20px',
                      textAlign: 'center',
                      background: 'var(--color-bg-subtle, #f8fafc)',
                      border: '2px dashed var(--color-border, #cbd5e1)',
                      borderRadius: '12px',
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      gap: '8px',
                      marginBottom: 'var(--space-4)',
                    }}
                  >
                    <Lock size={32} style={{ color: '#64748b' }} />
                    <h4 style={{ margin: 0, fontSize: '17px', fontWeight: 700, color: 'var(--color-text, #0f172a)' }}>
                      Full Clinical Records Locked Pending Physical Identity Confirmation
                    </h4>
                    <p style={{ margin: 0, fontSize: '13px', color: 'var(--color-text-muted, #64748b)', maxWidth: '540px', lineHeight: 1.5 }}>
                      To protect patient safety and prevent misidentification in trauma situations, attending physicians must visually verify the patient above and click <strong>&ldquo;Confirm Physical Identity Matches NFC Record&rdquo;</strong> to unlock full medical encounter history, hospital admissions, and AI-analyzed reports.
                    </p>
                  </div>
                ) : (
                  <>
                {/* ── 2. CRITICAL CLINICAL EHR PROFILE ── */}
                <div className="clinical-section-block">
                  <div className="clinical-section-header">
                    <div className="clinical-section-header__title">
                      <Stethoscope size={18} className="text-primary" />
                      <h4>Critical Emergency Medical History</h4>
                    </div>
                    <span className="clinical-section-header__tag">Priority Triage</span>
                  </div>

                  {latestRecord?.notes && (
                    <div className="clinical-notes-banner">
                      <AlertTriangle size={18} className="text-warning" style={{ flexShrink: 0, marginTop: '2px' }} />
                      <div>
                        <strong>Attending Physician Directives:</strong>
                        <p style={{ margin: '2px 0 0' }}>{latestRecord.notes}</p>
                      </div>
                    </div>
                  )}

                  {latestRecord ? (
                    <div className="clinical-cards-grid">
                      {/* Card 1: Allergies (High Visibility Red/Amber) */}
                      <div className="clinical-card clinical-card--allergies">
                        <div className="clinical-card__header">
                          <AlertCircle size={18} className="text-emergency" />
                          <h5>Known Drug &amp; Food Allergies</h5>
                        </div>
                        <div className="clinical-card__body">
                          {latestRecord.allergies ? (
                            <p className="clinical-alert-text">{latestRecord.allergies}</p>
                          ) : (
                            <p className="clinical-empty-text">None documented on profile.</p>
                          )}
                        </div>
                      </div>

                      {/* Card 2: Active Conditions (Blue Accent) */}
                      <div className="clinical-card clinical-card--conditions">
                        <div className="clinical-card__header">
                          <Activity size={18} className="text-primary" />
                          <h5>Active Medical Conditions</h5>
                        </div>
                        <div className="clinical-card__body">
                          {latestRecord.conditions ? (
                            <p className="clinical-condition-text">{latestRecord.conditions}</p>
                          ) : (
                            <p className="clinical-empty-text">No chronic conditions recorded.</p>
                          )}
                        </div>
                      </div>

                      {/* Card 3: Current Prescriptions (Green Accent) */}
                      <div className="clinical-card clinical-card--meds">
                        <div className="clinical-card__header">
                          <Pill size={18} style={{ color: '#059669' }} />
                          <h5>Current Prescriptions</h5>
                        </div>
                        <div className="clinical-card__body">
                          {latestRecord.medications ? (
                            <p className="clinical-med-text">{latestRecord.medications}</p>
                          ) : (
                            <p className="clinical-empty-text">No active prescriptions.</p>
                          )}
                        </div>
                      </div>

                      {/* Card 4: Past Surgeries (Slate Accent) */}
                      <div className="clinical-card clinical-card--surgeries">
                        <div className="clinical-card__header">
                          <FileText size={18} style={{ color: '#475569' }} />
                          <h5>Past Surgeries &amp; Procedures</h5>
                        </div>
                        <div className="clinical-card__body">
                          {latestRecord.past_surgeries ? (
                            <p className="clinical-surgery-text">{latestRecord.past_surgeries}</p>
                          ) : (
                            <p className="clinical-empty-text">No surgical procedures recorded.</p>
                          )}
                        </div>
                      </div>
                    </div>
                  ) : (
                    <p className="clinical-empty-text">No prior medical records on file for this patient.</p>
                  )}
                </div>

                {/* ── 3. EMERGENCY CONTACTS (ACTIONABLE CARDS WITH 1-TAP CALL) ── */}
                <div className="clinical-section-block">
                  <div className="clinical-section-header">
                    <div className="clinical-section-header__title">
                      <PhoneCall size={18} className="text-primary" />
                      <h4>Verified Emergency Contacts</h4>
                    </div>
                    <span className="clinical-section-header__tag">Direct Call</span>
                  </div>

                  <div className="clinical-contacts-grid">
                    {/* Primary Contact */}
                    <div className="clinical-contact-card">
                      <div className="clinical-contact-card__info">
                        <span className="clinical-contact-card__role">PRIMARY EMERGENCY CONTACT</span>
                        <h5 className="clinical-contact-card__name">
                          {fullChart.emergency_name_1 || fullChart.emergency_contacts?.[0]?.name || 'Primary Contact'}
                          {fullChart.emergency_relation_1 && (
                            <span className="clinical-relation-pill">{fullChart.emergency_relation_1}</span>
                          )}
                        </h5>
                        <p className="clinical-contact-card__phone">
                          {fullChart.emergency_phone_1 || fullChart.emergency_contacts?.[0]?.phone || 'No phone recorded'}
                        </p>
                      </div>
                      {(fullChart.emergency_phone_1 || fullChart.emergency_contacts?.[0]?.phone) && (
                        <div className="clinical-contact-card__actions">
                          <a
                            href={`tel:${fullChart.emergency_phone_1 || fullChart.emergency_contacts[0].phone}`}
                            className="ui-btn ui-btn--primary ui-btn--sm"
                            title="Call contact immediately"
                          >
                            <Phone size={14} /> Call
                          </a>
                        </div>
                      )}
                    </div>

                    {/* Secondary Contact (if present) */}
                    {(fullChart.emergency_name_2 || (fullChart.emergency_contacts?.length > 1 && fullChart.emergency_contacts[1].phone)) && (
                      <div className="clinical-contact-card">
                        <div className="clinical-contact-card__info">
                          <span className="clinical-contact-card__role">SECONDARY EMERGENCY CONTACT</span>
                          <h5 className="clinical-contact-card__name">
                            {fullChart.emergency_name_2 || fullChart.emergency_contacts[1].name}
                            {fullChart.emergency_relation_2 && (
                              <span className="clinical-relation-pill">{fullChart.emergency_relation_2}</span>
                            )}
                          </h5>
                          <p className="clinical-contact-card__phone">
                            {fullChart.emergency_phone_2 || fullChart.emergency_contacts[1].phone}
                          </p>
                        </div>
                        <div className="clinical-contact-card__actions">
                          <a
                            href={`tel:${fullChart.emergency_phone_2 || fullChart.emergency_contacts[1].phone}`}
                            className="ui-btn ui-btn--secondary ui-btn--sm"
                            title="Call contact immediately"
                          >
                            <Phone size={14} /> Call
                          </a>
                        </div>
                      </div>
                    )}
                  </div>
                </div>

                {/* ── 4. COMPLETE MEDICAL REPORTS & ENCOUNTER ARCHIVE (EVERY REPORT) ── */}
                <div className="clinical-section-block">
                  <div className="clinical-section-header">
                    <div className="clinical-section-header__title">
                      <FileText size={18} className="text-primary" />
                      <h4>Every Medical Report &amp; Clinical Encounter ({records.length})</h4>
                    </div>
                    <span className="clinical-section-header__tag">Full Longitudinal History</span>
                  </div>

                  {records.length > 0 ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
                      {records.map((r, index) => (
                        <div key={r.id || index} className="clinical-report-card">
                          <div className="clinical-report-card__header">
                            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                              <Badge variant={index === 0 ? "primary" : "secondary"} size="sm">
                                {index === 0 ? "Latest Medical Report" : `Report #${records.length - index}`}
                              </Badge>
                              <span className="clinical-report-date">
                                <Calendar size={13} />
                                {new Date(r.created_at).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}
                              </span>
                            </div>
                            {r.notes && (
                              <span className="clinical-report-tag">
                                <Sparkles size={12} /> Directives Attached
                              </span>
                            )}
                          </div>

                          <div className="clinical-report-grid">
                            <div className="clinical-report-item">
                              <span className="clinical-sublabel">Diagnosis / Reported Conditions:</span>
                              <p style={{ color: 'var(--color-primary, #0284c7)', fontWeight: 600 }}>{r.conditions || 'None documented'}</p>
                            </div>
                            <div className="clinical-report-item">
                              <span className="clinical-sublabel">Allergies Documented:</span>
                              <p style={{ color: r.allergies ? '#dc2626' : 'inherit', fontWeight: r.allergies ? 600 : 400 }}>{r.allergies || 'None documented'}</p>
                            </div>
                            <div className="clinical-report-item">
                              <span className="clinical-sublabel">Prescribed Medications:</span>
                              <p style={{ color: '#059669', fontWeight: 600 }}>{r.medications || 'None prescribed'}</p>
                            </div>
                            <div className="clinical-report-item">
                              <span className="clinical-sublabel">Past Surgeries / Procedures:</span>
                              <p>{r.past_surgeries || 'None'}</p>
                            </div>
                          </div>

                          {r.notes && (
                            <div className="clinical-report-notes">
                              <span className="clinical-sublabel" style={{ color: 'inherit' }}>Physician Clinical Directives &amp; Examination Notes:</span>
                              <p>{r.notes}</p>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="clinical-empty-text">No prior medical reports on file for this patient.</p>
                  )}
                </div>

                {/* ── 5. HOSPITAL INPATIENT ADMISSIONS & DISCHARGE REPORTS ── */}
                {fullChart.admissions && fullChart.admissions.length > 0 && (
                  <div className="clinical-section-block">
                    <div className="clinical-section-header">
                      <div className="clinical-section-header__title">
                        <Activity size={18} className="text-primary" />
                        <h4>Hospital Inpatient Admissions &amp; Episodes ({fullChart.admissions.length})</h4>
                      </div>
                      <span className="clinical-section-header__tag">Inpatient Care</span>
                    </div>

                    <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-3)' }}>
                      {fullChart.admissions.map((adm) => (
                        <div key={adm.id} className="clinical-admission-card">
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px', flexWrap: 'wrap', gap: '8px' }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                              <Badge variant={adm.status === 'ADMITTED' ? 'emergency' : 'secondary'} size="sm">
                                {adm.status}
                              </Badge>
                              <strong style={{ fontSize: '14px' }}>Episode #{adm.id}</strong>
                            </div>
                            <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                              Admitted: {new Date(adm.admission_date).toLocaleDateString()}
                              {adm.discharge_date ? ` • Discharged: ${new Date(adm.discharge_date).toLocaleDateString()}` : ''}
                            </span>
                          </div>
                          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '8px', fontSize: '13px' }}>
                            <div>
                              <span className="clinical-sublabel">Primary Diagnosis:</span>
                              <p style={{ margin: '2px 0', fontWeight: 600, color: 'var(--color-text-primary)' }}>{adm.diagnosis}</p>
                            </div>
                            <div>
                              <span className="clinical-sublabel">Treatment Protocol:</span>
                              <p style={{ margin: '2px 0', color: 'var(--color-text-secondary)' }}>{adm.treatment || 'Observation & Conservative Management'}</p>
                            </div>
                            {adm.doctor_name && (
                              <div>
                                <span className="clinical-sublabel">Attending Clinician:</span>
                                <p style={{ margin: '2px 0', color: 'var(--color-text-secondary)' }}>{adm.doctor_name}</p>
                              </div>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* ── 6. PATIENT-UPLOADED REPORTS & AI DISEASE SCANNER ── */}
                <div className="clinical-section-block">
                  <div className="clinical-section-header">
                    <div className="clinical-section-header__title">
                      <FileText size={18} className="text-primary" />
                      <h4>AI-Analyzed Patient Uploaded Reports &amp; Disease Highlights ({fullChart.uploaded_documents?.length || 0})</h4>
                    </div>
                    <span className="clinical-section-header__tag" style={{ background: '#ede9fe', color: '#6d28d9', borderColor: '#c4b5fd' }}>
                      AI Vision &amp; Synthesis
                    </span>
                  </div>

                  {(!fullChart.uploaded_documents || fullChart.uploaded_documents.length === 0) ? (
                    <p className="clinical-empty-text">No scanned or uploaded medical records submitted by patient.</p>
                  ) : (
                    <div className="clinical-docs-grid">
                      {fullChart.uploaded_documents.map((doc) => (
                        <div key={doc.id} className="clinical-doc-card">
                          <div className="clinical-doc-card__header">
                            <div>
                              <h4 className="clinical-doc-card__title">{doc.title}</h4>
                              <p className="clinical-doc-card__meta">
                                Uploaded: {new Date(doc.uploaded_at).toLocaleDateString()} • {doc.file_name} ({(doc.file_size / 1024).toFixed(0)} KB)
                              </p>
                            </div>
                            <span className={`clinical-triage-chip ${doc.triage_level?.includes('CRITICAL') ? 'critical' : 'active'}`}>
                              {doc.triage_level}
                            </span>
                          </div>

                          {/* Highlighted Diseases */}
                          {doc.highlighted_diseases && doc.highlighted_diseases.length > 0 && (
                            <div className="clinical-doc-diseases">
                              <span className="clinical-doc-diseases__label">Highlighted Important Diseases &amp; Conditions:</span>
                              <div className="clinical-disease-chips-row">
                                {doc.highlighted_diseases.map((dis, idx) => (
                                  <span
                                    key={idx}
                                    className={`clinical-disease-chip ${dis.severity === 'CRITICAL' ? 'critical' : dis.severity === 'HIGH' ? 'high' : 'moderate'}`}
                                    title={dis.warning}
                                  >
                                    🩺 <strong>{dis.name}</strong> [{dis.severity}]
                                  </span>
                                ))}
                              </div>
                            </div>
                          )}

                          {/* AI Clinical Summary */}
                          {doc.ai_summary && (
                            <div className="clinical-doc-summary-box">
                              <div className="clinical-doc-summary-header">
                                <Bot size={16} className="text-primary" />
                                <strong>AI Clinical Synthesis:</strong>
                              </div>
                              <p className="clinical-doc-summary-text">{doc.ai_summary}</p>
                            </div>
                          )}

                          {/* Detected Medications & Allergies */}
                          {((doc.detected_medications && doc.detected_medications.length > 0) || (doc.detected_allergies && doc.detected_allergies.length > 0)) && (
                            <div className="clinical-doc-tags-row">
                              {doc.detected_allergies?.map((alg, idx) => (
                                <span key={idx} className="clinical-allergy-chip">⚠️ Allergy: {alg}</span>
                              ))}
                              {doc.detected_medications?.map((med, idx) => (
                                <span key={idx} className="clinical-med-chip">💊 Rx: {med}</span>
                              ))}
                            </div>
                          )}

                          {/* Download / View Button */}
                          <div className="clinical-doc-card__actions">
                            <a
                              href={getAuthenticatedDownloadUrl(doc.download_url)}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="ui-btn ui-btn--sm ui-btn--secondary"
                            >
                              <ExternalLink size={14} /> View Original Document / Scan
                            </a>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
                  </>
                )}
              </CardContent>
            </Card>
          ) : protectedProfile?.role === 'receptionist' ? (
            /* Authorized Receptionist View: Name + Admissions/Billing ONLY */
            <Card variant="clinical" className="clinical-unlocked-card">
              <CardHeader className="clinical-unlocked-card__header">
                <div className="clinical-unlocked-card__auth-status">
                  <ShieldCheck size={22} className="text-success" aria-hidden="true" />
                  <div>
                    <h3 className="clinical-unlocked-card__title">Verified Receptionist View</h3>
                    <p className="clinical-unlocked-card__subtitle">
                      Admissions &amp; billing scope only (photo and clinical history withheld). Recorded in audit log.
                    </p>
                  </div>
                </div>
                <Button variant="outline" size="sm" icon={LogOut} onClick={handleDoctorLogout}>
                  Sign Out
                </Button>
              </CardHeader>
              <CardContent>
                <div style={{ marginBottom: '16px' }}>
                  <span className="clinical-label">VERIFIED PATIENT NAME</span>
                  <div style={{ fontSize: '20px', fontWeight: 700 }}>{protectedProfile.name}</div>
                </div>

                <h4 className="clinical-section-title">Admissions &amp; Billing ({protectedProfile.admissions?.length || 0})</h4>
                {protectedProfile.admissions?.length ? (
                  <div style={{ display: 'grid', gap: '12px' }}>
                    {protectedProfile.admissions.map((adm) => (
                      <div key={adm.id} style={{ padding: '12px', border: '1px solid var(--color-border, #e2e8f0)', borderRadius: '8px' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
                          <strong>Admission #{adm.id} &bull; {adm.status}</strong>
                          <span className="text-muted" style={{ fontSize: '13px' }}>
                            {new Date(adm.admission_date).toLocaleDateString()} &bull; {adm.doctor_name || 'Attending Staff'}
                          </span>
                        </div>
                        {adm.bill && (
                          <div style={{ marginTop: '8px', fontSize: '14px' }}>
                            <span>Bill Status: <strong>{adm.bill.status}</strong> &bull; Total: <strong>₹{Number(adm.bill.total_amount).toLocaleString()}</strong></span>
                          </div>
                        )}
                        {adm.claim && (
                          <div style={{ marginTop: '4px', fontSize: '13px', color: 'var(--color-text-muted)' }}>
                            Claim {adm.claim.claim_reference_number || adm.claim.id} ({adm.claim.status}) &bull; Policy #{adm.claim.policy_number}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="clinical-empty-text">No admissions or bills on file.</p>
                )}
              </CardContent>
            </Card>
          ) : protectedProfile?.role === 'claims_officer' ? (
            /* Authorized Claims Officer View: Name + Claim Bill, Diagnosis & Treatment ONLY */
            <Card variant="clinical" className="clinical-unlocked-card">
              <CardHeader className="clinical-unlocked-card__header">
                <div className="clinical-unlocked-card__auth-status">
                  <ShieldCheck size={22} className="text-success" aria-hidden="true" />
                  <div>
                    <h3 className="clinical-unlocked-card__title">Verified Claims Officer View</h3>
                    <p className="clinical-unlocked-card__subtitle">
                      Claim-scoped bill, diagnosis, and treatment only (no photo or full medical history). Recorded in audit log.
                    </p>
                  </div>
                </div>
                <Button variant="outline" size="sm" icon={LogOut} onClick={handleDoctorLogout}>
                  Sign Out
                </Button>
              </CardHeader>
              <CardContent>
                <div style={{ marginBottom: '16px' }}>
                  <span className="clinical-label">VERIFIED CLAIMANT NAME</span>
                  <div style={{ fontSize: '20px', fontWeight: 700 }}>{protectedProfile.name}</div>
                </div>

                <h4 className="clinical-section-title">Carrier Claims ({protectedProfile.claims?.length || 0})</h4>
                {protectedProfile.claims?.length ? (
                  <div style={{ display: 'grid', gap: '12px' }}>
                    {protectedProfile.claims.map((c) => (
                      <div key={c.id} style={{ padding: '12px', border: '1px solid var(--color-border, #e2e8f0)', borderRadius: '8px' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', marginBottom: '6px' }}>
                          <strong>{c.claim_reference_number || `Claim #${c.id}`} &bull; {c.status}</strong>
                          <span>Policy #{c.policy_number}</span>
                        </div>
                        <p style={{ margin: '4px 0', fontSize: '14px' }}><strong>Diagnosis:</strong> {c.diagnosis}</p>
                        <p style={{ margin: '4px 0', fontSize: '14px' }}><strong>Treatment:</strong> {c.treatment || 'Not recorded'}</p>
                        {c.bill && (
                          <p style={{ margin: '4px 0', fontSize: '14px' }}>
                            <strong>Bill Total:</strong> ₹{Number(c.bill.total_amount).toLocaleString()} ({c.bill.status}) &bull; <strong>Claimed:</strong> ₹{Number(c.claimed_amount).toLocaleString()}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="clinical-empty-text">No claims associated with your carrier on this HealthTag.</p>
                )}
              </CardContent>
            </Card>
          ) : protectedProfile ? (
            /* Authenticated Patient (Self) or Admin View */
            <Card variant="clinical" className="clinical-unlocked-card">
              <CardHeader className="clinical-unlocked-card__header">
                <div className="clinical-unlocked-card__auth-status">
                  <ShieldCheck size={22} className="text-success" aria-hidden="true" />
                  <div>
                    <h3 className="clinical-unlocked-card__title">Verified Identity View ({protectedProfile.role})</h3>
                    <p className="clinical-unlocked-card__subtitle">
                      Access recorded in the patient&apos;s audit log.
                    </p>
                  </div>
                </div>
                <Button variant="outline" size="sm" icon={LogOut} onClick={handleDoctorLogout}>
                  Sign Out
                </Button>
              </CardHeader>
              <CardContent>
                <div>
                  <span className="clinical-label">PATIENT LEGAL NAME</span>
                  <div style={{ fontSize: '20px', fontWeight: 700 }}>{protectedProfile.name}</div>
                </div>
              </CardContent>
            </Card>
          ) : (
            /* Restricted Verified Login & Doctor Portal */
            <Card variant="restricted" className="doctor-gate-card">
              <CardHeader className="doctor-gate-card__header">
                <div className="doctor-gate-card__icon-wrap">
                  <Stethoscope size={24} aria-hidden="true" />
                </div>
                <div>
                  <CardTitle as="h3">Medical Personnel & Clinicians</CardTitle>
                  <CardSubtitle>
                    Authenticate with your verified medical license to unlock full EHR records, address, and contraindications.
                  </CardSubtitle>
                </div>
              </CardHeader>

              <CardContent>
                {/* Tab Switcher */}
                <div className="doctor-gate-tabs" role="tablist">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={activeTab === 'login'}
                    className={`doctor-gate-tab ${activeTab === 'login' ? 'is-active' : ''}`}
                    onClick={() => setActiveTab('login')}
                  >
                    <LogIn size={16} aria-hidden="true" /> Doctor Sign In
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={activeTab === 'signup'}
                    className={`doctor-gate-tab ${activeTab === 'signup' ? 'is-active' : ''}`}
                    onClick={() => setActiveTab('signup')}
                  >
                    <UserPlus size={16} aria-hidden="true" /> Doctor Sign Up
                  </button>
                </div>

                {/* Tab 1: Doctor Sign In */}
                {activeTab === 'login' && (
                  <div className="doctor-gate-panel" role="tabpanel">
                    {loginError && (
                      <Alert variant="danger" onClose={() => setLoginError(null)}>
                        {loginError}
                      </Alert>
                    )}

                    {unverifiedNotice && (
                      <Alert variant="warning" title="License Verification Pending">
                        Your physician account is registered but awaiting administrative verification. Clinical histories remain locked until approved.
                      </Alert>
                    )}

                    <form onSubmit={handleDoctorLogin} className="doctor-auth-form">
                      <Input
                        label="Doctor Username"
                        required
                        placeholder="doctor_verified"
                        value={loginForm.username}
                        onChange={(e) => setLoginForm({ ...loginForm, username: e.target.value })}
                        autoComplete="username"
                      />

                      <Input
                        label="Password"
                        type="password"
                        required
                        placeholder="••••••••"
                        value={loginForm.password}
                        onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })}
                        autoComplete="current-password"
                      />

                      <Button
                        type="submit"
                        variant="primary"
                        size="lg"
                        fullWidth
                        loading={loginLoading}
                        icon={ArrowRight}
                        iconPosition="right"
                      >
                        Authenticate & Unlock Clinical EHR
                      </Button>
                    </form>

                    {/* Quick Dev Credential Fillers */}
                    <div className="dev-credentials-box">
                      <span className="dev-credentials-box__label">Demo Credentials:</span>
                      <div className="dev-credentials-box__buttons">
                        <button
                          type="button"
                          className="ui-btn ui-btn--outline ui-btn--sm"
                          onClick={() => fillQuickDoctor('doctor_verified', 'Doctor123!')}
                        >
                          <ShieldCheck size={14} className="text-success" aria-hidden="true" /> Dr. Emily (Verified)
                        </button>
                        <button
                          type="button"
                          className="ui-btn ui-btn--outline ui-btn--sm"
                          onClick={() => fillQuickDoctor('doctor_pending', 'Doctor123!')}
                        >
                          <AlertTriangle size={14} className="text-warning" aria-hidden="true" /> Dr. James (Pending)
                        </button>
                      </div>
                      <div style={{ marginTop: '10px', fontSize: '12px' }}>
                        <Link to={`/login?redirect=/t/${token}`} style={{ color: 'var(--color-primary)', textDecoration: 'underline' }}>
                          Verified Receptionist, Claims Officer, or Patient? Sign in here &rarr;
                        </Link>
                      </div>
                    </div>
                  </div>
                )}

                {/* Tab 2: Doctor Sign Up */}
                {activeTab === 'signup' && (
                  <div className="doctor-gate-panel" role="tabpanel">
                    {signupSuccess && <Alert variant="success">{signupSuccess}</Alert>}
                    {signupError && <Alert variant="danger">{signupError}</Alert>}

                    <form onSubmit={handleDoctorSignup} className="doctor-auth-form">
                      <div className="form-row-duo">
                        <Input
                          label="First Name"
                          required
                          placeholder="Emily"
                          value={signupForm.first_name}
                          onChange={(e) => setSignupForm({ ...signupForm, first_name: e.target.value })}
                        />
                        <Input
                          label="Last Name"
                          required
                          placeholder="Stone"
                          value={signupForm.last_name}
                          onChange={(e) => setSignupForm({ ...signupForm, last_name: e.target.value })}
                        />
                      </div>

                      <Input
                        label="Doctor Username"
                        required
                        placeholder="dr_estone"
                        value={signupForm.username}
                        onChange={(e) => setSignupForm({ ...signupForm, username: e.target.value })}
                      />

                      <Input
                        label="Hospital Email"
                        type="email"
                        required
                        placeholder="doctor@hospital.org"
                        value={signupForm.email}
                        onChange={(e) => setSignupForm({ ...signupForm, email: e.target.value })}
                      />

                      <Input
                        label="Password (min 8 chars)"
                        type="password"
                        required
                        minLength={8}
                        placeholder="••••••••"
                        value={signupForm.password}
                        onChange={(e) => setSignupForm({ ...signupForm, password: e.target.value })}
                      />

                      <Input
                        label="Medical License / Registration No."
                        required
                        placeholder="e.g. MD-123456"
                        value={signupForm.license_no}
                        onChange={(e) => setSignupForm({ ...signupForm, license_no: e.target.value })}
                        helperText="Physician credentials are automatically vetted against state medical council registries."
                      />

                      <Button
                        type="submit"
                        variant="primary"
                        size="lg"
                        fullWidth
                        loading={signupLoading}
                        icon={UserPlus}
                      >
                        Submit Doctor Registration
                      </Button>
                    </form>
                  </div>
                )}
              </CardContent>
            </Card>
          )}
        </section>

        {/* ─────────────────────────────────────────────────────────────
            SECTION 3: PUBLIC PRIVACY FOOTER
           ───────────────────────────────────────────────────────────── */}
        <footer className="emergency-footer">
          <div className="emergency-footer__pill">
            <Shield size={14} aria-hidden="true" />
            <span>Healthcare Data Minimization Protocol &bull; Clinical history and home address restricted to verified doctors.</span>
          </div>
        </footer>
      </div>
    </main>
  );
}
