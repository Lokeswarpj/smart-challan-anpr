import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import {
  Receipt,
  CheckCircle2,
  AlertCircle,
  ArrowLeft,
  ShieldCheck,
  AlertTriangle,
  Lock,
  CheckSquare,
  Square,
  Info,
  Car,
  Bike,
  Truck,
  QrCode,
  Send,
  Download,
  Clock
} from 'lucide-react';
import PageHeader from '../components/layout/PageHeader';
import Button from '../components/common/Button';
import Input from '../components/common/Input';
import Modal from '../components/common/Modal';
import Badge from '../components/common/Badge';
import { VIOLATION_TYPES } from '../mocks/challans';
import { challanService } from '../services/challanService';
import { vehicleService } from '../services/vehicleService';
import apiClient from '../services/apiClient';
import { useAuth } from '../context/AuthContext';

/**
 * Normalizes vehicle class into one of: '2W', '4W', '3W', 'COMMERCIAL'
 */
export function getNormalizedCategory(vehicle) {
  if (!vehicle) return '4W';
  if (vehicle.vehicle_category) return vehicle.vehicle_category.toUpperCase();
  const vc = (vehicle.vehicle_class || '').toLowerCase();
  if (vc.includes('motorcycle') || vc.includes('two-wheeler') || vc.includes('scooter') || vc.includes('bike') || vc.includes('2-wheeler')) {
    return '2W';
  }
  if (vc.includes('auto') || vc.includes('three-wheeler') || vc.includes('3-wheeler') || vc.includes('rickshaw')) {
    return '3W';
  }
  if (vc.includes('commercial goods') || vc.includes('hgv') || vc.includes('hmv') || vc.includes('truck') || vc.includes('bus') || vc.includes('heavy')) {
    return 'COMMERCIAL';
  }
  return '4W';
}

/**
 * Evaluates whether a given violation can legally be issued against a vehicle
 * based on vehicle type and real-time central RTO document records.
 */
function getViolationEligibility(violation, vehicle) {
  if (!vehicle || !violation) {
    return { allowed: true, reason: null };
  }

  const category = getNormalizedCategory(vehicle);
  const applicable = violation.applicable_to || ['ALL'];

  // Check vehicle type applicability
  if (!applicable.includes('ALL') && !applicable.includes(category)) {
    return {
      allowed: false,
      reason: `Violation '${violation.title}' is not applicable to ${category} vehicles.`
    };
  }

  // Roadside violations (observed on duty) are allowed if applicable to vehicle type
  if (violation.type === 'roadside' || violation.category === 'moving') {
    return { allowed: true, reason: null };
  }

  // Statutory document violations are strictly checked against registry status
  if (violation.type === 'document' || violation.category === 'statutory') {
    if (!vehicle.documents) return { allowed: true, reason: null };

    // 1. PUC Certificate
    if (violation.code === 'VIO-PUC-EXP' || violation.documentKey === 'puc') {
      const puc = vehicle.documents.puc;
      if (puc && (puc.status === 'valid' || (puc.days_left !== undefined && puc.days_left > 0))) {
        return {
          allowed: false,
          reason: `PUC Certificate is currently VALID in central RTO records until ${puc.expiry_date || 'future date'}.`
        };
      }
    }

    // 2. Insurance
    if (violation.code === 'VIO-INS-EXP' || violation.documentKey === 'insurance') {
      const ins = vehicle.documents.insurance;
      if (ins && (ins.status === 'valid' || (ins.days_left !== undefined && ins.days_left > 0))) {
        return {
          allowed: false,
          reason: `Vehicle Insurance is currently VALID in central RTO records until ${ins.expiry_date || 'future date'}.`
        };
      }
    }

    // 3. RC (Registration Certificate)
    if (violation.code === 'VIO-RC-EXP' || violation.documentKey === 'rc') {
      const rc = vehicle.documents.rc;
      if (rc && (rc.status === 'valid' || (rc.days_left !== undefined && rc.days_left > 0))) {
        return {
          allowed: false,
          reason: `Registration Certificate (RC) is currently VALID in central RTO records until ${rc.expiry_date || 'future date'}.`
        };
      }
    }

    // 4. Road Tax
    if (violation.code === 'VIO-TAX-PENDING' || violation.documentKey === 'road_tax') {
      const tax = vehicle.documents.road_tax;
      if (tax && (tax.status === 'paid' || (tax.days_left !== undefined && tax.days_left > 0))) {
        return {
          allowed: false,
          reason: `Road Tax is currently PAID in central RTO records until ${tax.valid_until || 'future date'}.`
        };
      }
    }
  }

  return { allowed: true, reason: null };
}

export default function CreateChallan() {
  const [registrationNumber, setRegistrationNumber] = useState('');
  const [ownerName, setOwnerName] = useState('');
  const [vehicle, setVehicle] = useState(null);
  const [lookupLoading, setLookupLoading] = useState(false);
  const [selectedViolationCodes, setSelectedViolationCodes] = useState([]);
  const [locationName, setLocationName] = useState('Indiranagar 100ft Road Signal, Bengaluru');
  const [notes, setNotes] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState(false);
  const [createdChallan, setCreatedChallan] = useState(null);
  const [settlingPayment, setSettlingPayment] = useState(false);
  const [deferringPayment, setDeferringPayment] = useState(false);
  const [settlementFeedback, setSettlementFeedback] = useState(null);
  const [smsPhone, setSmsPhone] = useState('');
  const [qrError, setQrError] = useState(false);

  const { officer } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const vehicleCategory = getNormalizedCategory(vehicle);

  // Selected violation objects
  const selectedViolations = VIOLATION_TYPES.filter((v) =>
    selectedViolationCodes.includes(v.code)
  );

  // Cumulative fine amount
  const totalFineAmount = selectedViolations.reduce((sum, v) => sum + (v.fine || 0), 0);

  // Check if all 4 core documents are completely compliant
  const isAllDocumentsCompliant = Boolean(
    vehicle &&
    vehicle.documents &&
    vehicle.documents.rc?.status === 'valid' &&
    vehicle.documents.insurance?.status === 'valid' &&
    vehicle.documents.puc?.status === 'valid' &&
    vehicle.documents.road_tax?.status === 'paid'
  );

  // Collect all expired documents for the loaded vehicle
  const getDetectedExpiredCodes = (v) => {
    if (!v || !v.documents) return [];
    const expired = [];
    if (v.documents.insurance?.status === 'expired') expired.push('VIO-INS-EXP');
    if (v.documents.puc?.status === 'expired') expired.push('VIO-PUC-EXP');
    if (v.documents.rc?.status === 'expired') expired.push('VIO-RC-EXP');
    if (v.documents.road_tax?.status === 'pending') expired.push('VIO-TAX-PENDING');
    return expired;
  };

  // Handle vehicle lookup and auto-load expired document violations
  const fetchVehicleAndAudit = async (plateNumber, requestedCodes = []) => {
    const clean = (plateNumber || '').replace(/[\s-]/g, '').toUpperCase();
    if (!clean) return;

    setLookupLoading(true);
    try {
      const v = await vehicleService.lookupVehicle(clean);
      setVehicle(v);
      if (v?.owner_name) {
        setOwnerName(v.owner_name);
      }

      // 1. AUTOMATICALLY detect ALL expired/pending document violations in a single step
      const autoExpiredCodes = getDetectedExpiredCodes(v);

      // 2. Combine with any specific violations requested via URL
      const combinedCodes = [...autoExpiredCodes];
      if (requestedCodes && requestedCodes.length > 0) {
        requestedCodes.forEach((code) => {
          const targetVio = VIOLATION_TYPES.find((item) => item.code === code);
          if (targetVio) {
            const elig = getViolationEligibility(targetVio, v);
            if (elig.allowed && !combinedCodes.includes(code)) {
              combinedCodes.push(code);
            }
          }
        });
      }

      // Auto-populate the selected list with the detected violations
      setSelectedViolationCodes(combinedCodes);
    } catch {
      setVehicle(null);
    } finally {
      setLookupLoading(false);
    }
  };

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const reg = params.get('reg');
    const vioParam = params.get('violations') || params.get('violation') || '';
    const requested = vioParam ? vioParam.split(',').map((s) => s.trim()) : [];

    if (reg) {
      setRegistrationNumber(reg);
      fetchVehicleAndAudit(reg, requested);
    } else {
      setSelectedViolationCodes([]);
    }
  }, [location.search]);

  // When registration number is typed manually, auto-query on blur
  const handlePlateBlur = () => {
    if (registrationNumber.trim().length >= 5) {
      fetchVehicleAndAudit(registrationNumber, selectedViolationCodes);
    }
  };

  // Toggle a violation on or off
  const toggleViolation = (code) => {
    setError('');
    const targetVio = VIOLATION_TYPES.find((v) => v.code === code);
    if (!targetVio) return;

    if (selectedViolationCodes.includes(code)) {
      setSelectedViolationCodes((prev) => prev.filter((c) => c !== code));
      return;
    }

    // Check if adding this violation is legally allowed
    const elig = getViolationEligibility(targetVio, vehicle);
    if (!elig.allowed) {
      setError(`ACTION PROHIBITED: ${elig.reason}`);
      return;
    }

    setSelectedViolationCodes((prev) => [...prev, code]);
  };

  const handleSelectAllExpired = () => {
    const expired = getDetectedExpiredCodes(vehicle);
    setSelectedViolationCodes((prev) => Array.from(new Set([...prev, ...expired])));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    if (!registrationNumber.trim()) {
      setError('Vehicle Registration Number is mandatory.');
      return;
    }

    if (selectedViolationCodes.length === 0) {
      setError('Please select at least one violation offense to issue the challan.');
      return;
    }

    // Verify all selected violations are legally allowed
    for (const v of selectedViolations) {
      const eligibility = getViolationEligibility(v, vehicle);
      if (!eligibility.allowed) {
        setError(`ACTION PROHIBITED: ${eligibility.reason} Central traffic policy strictly forbids issuing false document non-compliance penalties on compliant vehicles.`);
        return;
      }
    }

    setLoading(true);
    try {
      const combinedCodes = selectedViolations.map((v) => v.code).join('+');
      const combinedTitles = selectedViolations.map((v) => v.title).join(' + ');
      const combinedSections = selectedViolations.map((v) => v.section).join(' + ');

      const created = await challanService.createChallan({
        registration_number: registrationNumber.toUpperCase().trim(),
        owner_name: ownerName || 'Vehicle Owner on Record',
        violation_code: combinedCodes,
        violation_title: combinedTitles,
        rule_section: combinedSections,
        fine_amount: totalFineAmount,
        location: locationName,
        due_date: new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString().split('T')[0],
        officer_name: officer?.name || 'Authorized Operator',
        officer_badge: officer?.badge_number || 'OP-01',
        notes: notes,
      });

      setSuccess(true);
      setCreatedChallan(created);
      setQrError(false);
      setSettlementFeedback(null);
      const defaultPhone = (created?.owner_phone || vehicle?.owner_phone || '').replace(/[^0-9]/g, '').slice(-10);
      setSmsPhone(defaultPhone);
    } catch (err) {
      setError(err.message || 'Failed to issue challan.');
    } finally {
      setLoading(false);
    }
  };

  const handleConfirmSpotPayment = async () => {
    if (!createdChallan || settlingPayment) return;
    setSettlingPayment(true);
    setSettlementFeedback(null);
    try {
      await challanService.updatePaymentStatus(createdChallan.id, 'paid');
      setCreatedChallan((prev) => (prev ? { ...prev, payment_status: 'paid' } : prev));

      const cleanPhone = (smsPhone || '').replace(/[^0-9]/g, '').slice(-10);
      if (cleanPhone.length === 10) {
        const smsRes = await challanService.dispatchReceipt(createdChallan.id, 'sms', cleanPhone, true);
        if (smsRes?.success) {
          setSettlementFeedback({
            type: 'success',
            message: `Spot payment confirmed (PAID)! Both Challan & Paid SMS sent to +91 ${cleanPhone}.`,
          });
        } else {
          setSettlementFeedback({
            type: 'warning',
            message: `Spot payment confirmed (PAID), but SMS failed: ${smsRes?.message || 'Traccar SMS Gateway unreachable.'}`,
          });
        }
      } else {
        setSettlementFeedback({
          type: 'warning',
          message: `Spot payment confirmed (${createdChallan.challan_number || createdChallan.id} marked PAID). Enter a 10-digit mobile number above to send SMS.`,
        });
      }
    } catch (err) {
      setSettlementFeedback({
        type: 'error',
        message: err?.message || 'Failed to confirm spot payment.',
      });
    } finally {
      setSettlingPayment(false);
    }
  };

  const handleDeferAndNotify = async () => {
    if (!createdChallan || deferringPayment) return;
    setDeferringPayment(true);
    setSettlementFeedback(null);
    const cleanPhone = (smsPhone || '').replace(/[^0-9]/g, '').slice(-10);
    if (cleanPhone.length === 10) {
      try {
        const res = await challanService.dispatchReceipt(createdChallan.id, 'sms', cleanPhone);
        setSettlementFeedback({
          type: res?.success ? 'success' : 'warning',
          message: res?.message || 'Due-date notice queued.',
        });
      } catch {
        // Proceed to dashboard even if SMS gateway is offline
      }
    }
    setDeferringPayment(false);
    navigate('/dashboard');
  };

  const handleSendPaidSms = async () => {
    if (!createdChallan || deferringPayment) return;
    const cleanPhone = (smsPhone || '').replace(/[^0-9]/g, '').slice(-10);
    if (cleanPhone.length !== 10) {
      setSettlementFeedback({ type: 'warning', message: 'Enter a valid 10-digit mobile number to send SMS.' });
      return;
    }
    setDeferringPayment(true);
    try {
      const res = await challanService.dispatchReceipt(createdChallan.id, 'sms', cleanPhone);
      setSettlementFeedback({
        type: res?.success ? 'success' : 'warning',
        message: res?.message || 'Receipt SMS sent.',
      });
    } catch (err) {
      setSettlementFeedback({ type: 'warning', message: err?.message || 'SMS dispatch failed.' });
    } finally {
      setDeferringPayment(false);
    }
  };

  // Group 1: Automated Document Violations (type === 'document' or category === 'statutory')
  const documentViolations = VIOLATION_TYPES.filter(
    (v) => v.type === 'document' || v.category === 'statutory'
  );

  // Group 2: Roadside Violations (type === 'roadside' or category === 'moving')
  // Dynamically filtered based on vehicle category!
  const roadsideViolations = VIOLATION_TYPES.filter((v) => {
    if (v.type !== 'roadside' && v.category !== 'moving') return false;
    if (!vehicle) return true; // Show all when no vehicle is loaded yet
    const applicable = v.applicable_to || ['ALL'];
    return applicable.includes('ALL') || applicable.includes(vehicleCategory);
  });

  // Collect violations hidden due to vehicle class filter (for officer transparency)
  const hiddenViolations = vehicle
    ? VIOLATION_TYPES.filter((v) => {
        if (v.type !== 'roadside' && v.category !== 'moving') return false;
        const applicable = v.applicable_to || ['ALL'];
        return !applicable.includes('ALL') && !applicable.includes(vehicleCategory);
      })
    : [];

  const detectedExpiredList = getDetectedExpiredCodes(vehicle);

  return (
    <div className="space-y-8 max-w-4xl mx-auto">
      <div className="flex items-center gap-3">
        <Link to="/challans" className="p-2 border border-primary bg-white hover:bg-surface shadow-brutal-sm">
          <ArrowLeft className="w-4 h-4 text-primary" />
        </Link>
        <PageHeader
          title="ISSUE DIGITAL CHALLAN"
          subtitle="Generate an enforceable statutory traffic fine with automated database document audit and vehicle-specific roadside violation rules."
        />
      </div>

      {success && !createdChallan && (
        <div className="p-4 bg-green-50 border-2 border-success text-success font-bold text-sm flex items-center gap-2 shadow-brutal-sm">
          <CheckCircle2 className="w-5 h-5 flex-shrink-0" />
          <span>Digital challan successfully created and logged to audit trail!</span>
        </div>
      )}

      {error && (
        <div className="p-4 bg-red-50 dark:bg-[#251010] border-2 border-danger text-danger font-bold text-sm flex items-center gap-2 shadow-brutal-sm">
          <AlertCircle className="w-5 h-5 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Vehicle Type & Classification Header Banner */}
      {vehicle && (
        <div className="p-4 bg-white dark:bg-surface border-2 border-primary shadow-brutal-sm flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="p-2.5 bg-accent text-primary border border-primary font-black">
              {vehicleCategory === '2W' && <Bike className="w-6 h-6" />}
              {vehicleCategory === '4W' && <Car className="w-6 h-6" />}
              {vehicleCategory === '3W' && <span className="font-mono text-sm font-black">3W</span>}
              {vehicleCategory === 'COMMERCIAL' && <Truck className="w-6 h-6" />}
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-heading text-sm font-black text-primary dark:text-white uppercase tracking-wider">
                  {vehicle.maker_model}
                </span>
                <span className="px-2 py-0.5 text-[11px] font-mono font-bold bg-primary text-accent border border-primary uppercase">
                  {vehicleCategory === '2W' && '🏍️ TWO-WHEELER (2W)'}
                  {vehicleCategory === '4W' && '🚗 FOUR-WHEELER (4W)'}
                  {vehicleCategory === '3W' && '🛺 THREE-WHEELER (3W)'}
                  {vehicleCategory === 'COMMERCIAL' && '🚛 COMMERCIAL VEHICLE'}
                </span>
                <span className="px-2 py-0.5 text-[10px] font-mono bg-gray-100 dark:bg-gray-800 text-secondary dark:text-gray-300 border border-gray-300 dark:border-gray-700">
                  {vehicle.vehicle_class}
                </span>
              </div>
              <div className="text-xs font-mono text-secondary dark:text-gray-400 mt-1 flex items-center gap-2">
                <span>RTO: {vehicle.registered_rto}</span>
                <span>•</span>
                <span>Fuel: {vehicle.fuel_type}</span>
              </div>
            </div>
          </div>

          <div className="flex-shrink-0">
            {detectedExpiredList.length > 0 ? (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 bg-red-100 dark:bg-red-950/70 text-danger border-2 border-danger font-mono text-xs font-black">
                <AlertTriangle className="w-4 h-4" />
                <span>{detectedExpiredList.length} DOC VIOLATION{detectedExpiredList.length > 1 ? 'S' : ''} AUTO-LOADED</span>
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 px-3 py-1 bg-emerald-100 dark:bg-emerald-950/70 text-emerald-800 dark:text-emerald-300 border-2 border-emerald-600 font-mono text-xs font-bold">
                <ShieldCheck className="w-4 h-4" />
                <span>ALL 4 DOCUMENTS COMPLIANT</span>
              </span>
            )}
          </div>
        </div>
      )}

      {/* Real-time RTO Document Audit Status Banners */}
      {vehicle && isAllDocumentsCompliant && (
        <div className="p-4 bg-emerald-50 dark:bg-[#0e2417] border-2 border-emerald-600 dark:border-emerald-500 shadow-brutal-sm flex items-start gap-3">
          <ShieldCheck className="w-5 h-5 text-emerald-600 dark:text-emerald-400 mt-0.5 flex-shrink-0" />
          <div className="space-y-1">
            <div className="font-heading text-sm font-bold uppercase tracking-wider text-emerald-800 dark:text-emerald-300 flex items-center gap-2">
              <span>ALL VEHICLE DOCUMENTS ARE 100% COMPLIANT (CLEAN AUDIT)</span>
              <span className="text-[10px] font-mono px-2 py-0.5 bg-emerald-200 dark:bg-emerald-900/60 text-emerald-900 dark:text-emerald-200 border border-emerald-600 dark:border-emerald-500 font-bold">
                CENTRAL RTO VERIFIED
              </span>
            </div>
            <p className="text-xs font-sans text-emerald-700 dark:text-emerald-300/90 leading-relaxed">
              Central RTO records verify that Registration (RC), Insurance, Pollution (PUC), and Road Tax for <strong className="font-mono text-emerald-900 dark:text-emerald-200">{registrationNumber}</strong> are all active and up to date. Document non-compliance fines are <strong>strictly locked</strong> to protect against wrongful citations. You may select any observed roadside traffic violations below.
            </p>
          </div>
        </div>
      )}

      {vehicle && !isAllDocumentsCompliant && (
        <div className="p-4 bg-amber-50 dark:bg-[#251b10] border-2 border-amber-600 dark:border-amber-500 shadow-brutal-sm flex items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400 mt-0.5 flex-shrink-0" />
            <div className="space-y-1">
              <div className="font-heading text-sm font-bold uppercase tracking-wider text-amber-900 dark:text-amber-300 flex items-center gap-2">
                <span>{detectedExpiredList.length} STATUTORY DOCUMENT VIOLATION{detectedExpiredList.length > 1 ? 'S' : ''} DETECTED</span>
                <span className="text-[10px] font-mono px-2 py-0.5 bg-amber-200 dark:bg-amber-900/60 text-amber-900 dark:text-amber-200 border border-amber-600 dark:border-amber-400 font-bold">
                  AUTO-ADDED TO CHALLAN
                </span>
              </div>
              <p className="text-xs font-sans text-amber-800 dark:text-amber-300/90 leading-relaxed">
                Central RTO records indicate expired statutory documents for vehicle <strong className="font-mono">{registrationNumber}</strong>. These expired offenses have been <strong>automatically selected in a single step</strong> below. You can also select any roadside traffic violations observed on duty.
              </p>
            </div>
          </div>
          {detectedExpiredList.length > 0 && (
            <button
              type="button"
              onClick={handleSelectAllExpired}
              className="px-3 py-1.5 text-xs font-mono font-black bg-accent text-primary border-2 border-primary hover:bg-yellow-300 transition-colors shadow-brutal-sm flex-shrink-0 whitespace-nowrap"
            >
              RE-SELECT ALL EXPIRED ({detectedExpiredList.length})
            </button>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="bg-white dark:bg-surface border-2 border-primary shadow-brutal p-8 space-y-6">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div>
            <Input
              label="Vehicle Registration Number"
              placeholder="e.g. KA05NB3321"
              value={registrationNumber}
              onChange={(e) => setRegistrationNumber(e.target.value.toUpperCase())}
              onBlur={handlePlateBlur}
              className="font-mono font-bold tracking-wider"
              required
            />
            {lookupLoading && (
              <span className="text-[11px] font-mono text-secondary animate-pulse mt-1 block">
                Auditing Central RTO database records...
              </span>
            )}
          </div>

          <Input
            label="Registered Owner Name"
            placeholder="e.g. Viraj Tiwari"
            value={ownerName}
            onChange={(e) => setOwnerName(e.target.value)}
          />
        </div>

        {/* Multi-Violation Selection Container */}
        <div className="space-y-6">
          <div className="flex items-center justify-between pb-2 border-b border-primary/20">
            <div>
              <label className="text-sm font-heading font-black uppercase tracking-wider text-primary dark:text-white block">
                VIOLATION CITATIONS (MULTI-OFFENSE SUPPORT)
              </label>
              <span className="text-xs text-secondary dark:text-gray-400 font-sans">
                Type 1 (Automated document violations) are audited from the database; Type 2 (Roadside violations) are filtered by vehicle class.
              </span>
            </div>
            <div className="flex items-center gap-2">
              <span className="px-2.5 py-1 text-xs font-mono font-black bg-accent text-primary border border-primary shadow-brutal-sm">
                {selectedViolationCodes.length} SELECTED
              </span>
              {selectedViolationCodes.length > 0 && (
                <button
                  type="button"
                  onClick={() => setSelectedViolationCodes([])}
                  className="text-xs font-mono text-danger underline hover:text-red-700"
                >
                  Clear All
                </button>
              )}
            </div>
          </div>

          {/* Cumulative Total Fine Breakdown Card */}
          <div className="p-4 bg-surface dark:bg-surface-dark border-2 border-primary shadow-brutal-sm space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <span className="text-xs font-mono font-bold text-secondary dark:text-gray-400 uppercase block">
                  CONSOLIDATED PENALTY BREAKDOWN
                </span>
                <span className="text-sm font-bold text-primary dark:text-white">
                  {selectedViolationCodes.length === 0
                    ? 'No violations selected yet. Check offenses below.'
                    : `${selectedViolationCodes.length} Offense${selectedViolationCodes.length > 1 ? 's' : ''} Combined in Single Challan`}
                </span>
              </div>
              <div className="text-right">
                <span className="text-[10px] text-gray-500 font-mono block">TOTAL FINE AMOUNT</span>
                <span className="font-heading text-3xl text-danger font-black tracking-tight">
                  ₹{totalFineAmount.toLocaleString('en-IN')}
                </span>
              </div>
            </div>

            {/* Selected Chips List */}
            {selectedViolations.length > 0 && (
              <div className="pt-2 border-t border-primary/10 flex flex-wrap gap-2">
                {selectedViolations.map((v) => (
                  <div
                    key={v.code}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-mono font-bold bg-white dark:bg-surface border border-primary shadow-brutal-sm"
                  >
                    <span className="text-[10px] px-1 bg-primary text-accent font-mono font-bold">
                      {v.type === 'document' || v.category === 'statutory' ? 'DOC' : 'ROAD'}
                    </span>
                    <span className="text-primary dark:text-white">{v.title}</span>
                    <span className="text-danger font-black">₹{v.fine}</span>
                    <button
                      type="button"
                      onClick={() => toggleViolation(v.code)}
                      className="text-gray-400 hover:text-danger ml-1"
                      title="Remove violation"
                    >
                      ×
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* ================================================================= */}
          {/* SECTION 1: AUTOMATED DOCUMENT VIOLATIONS (DATABASE-AUDITED) */}
          {/* ================================================================= */}
          <div className="space-y-3 p-4 bg-gray-50 dark:bg-surface-dark border-2 border-primary">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-primary/20">
              <div>
                <div className="flex items-center gap-2">
                  <span className="px-2 py-0.5 text-xs font-mono font-black bg-primary text-accent">
                    TYPE 1
                  </span>
                  <span className="font-heading text-sm font-black text-primary dark:text-white uppercase tracking-wider">
                    AUTOMATED DOCUMENT VIOLATIONS (DATABASE-AUDITED)
                  </span>
                </div>
                <p className="text-xs text-secondary dark:text-gray-400 font-sans mt-0.5">
                  Audited directly from Central RTO records. Expired documents are automatically pre-selected in 1 click. Valid records are locked to prevent wrongful fines.
                </p>
              </div>

              {detectedExpiredList.length > 0 && (
                <button
                  type="button"
                  onClick={handleSelectAllExpired}
                  className="px-2.5 py-1 text-[11px] font-mono font-bold bg-amber-200 dark:bg-amber-900/60 text-amber-900 dark:text-amber-200 border border-amber-600 hover:bg-amber-300 transition-colors shadow-brutal-sm self-start sm:self-auto"
                >
                  ✓ RE-ADD ALL EXPIRED
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
              {documentViolations.map((v) => {
                const elig = getViolationEligibility(v, vehicle);
                const isChecked = selectedViolationCodes.includes(v.code);
                const isExpired = vehicle && !elig.allowed ? false : (
                  vehicle && elig.allowed && (
                    (v.documentKey === 'insurance' && vehicle.documents?.insurance?.status === 'expired') ||
                    (v.documentKey === 'puc' && vehicle.documents?.puc?.status === 'expired') ||
                    (v.documentKey === 'rc' && vehicle.documents?.rc?.status === 'expired') ||
                    (v.documentKey === 'road_tax' && vehicle.documents?.road_tax?.status === 'pending')
                  )
                );

                return (
                  <div
                    key={v.code}
                    onClick={() => elig.allowed && toggleViolation(v.code)}
                    className={`p-3.5 border-2 transition-all flex items-start justify-between gap-3 ${
                      !elig.allowed
                        ? 'opacity-55 bg-gray-100 dark:bg-gray-800/40 border-gray-300 dark:border-gray-700 cursor-not-allowed'
                        : isChecked
                        ? 'bg-amber-50 dark:bg-amber-950/40 border-primary dark:border-accent shadow-brutal-sm cursor-pointer'
                        : 'bg-white dark:bg-surface border-primary/40 hover:border-primary cursor-pointer'
                    }`}
                  >
                    <div className="flex items-start gap-2.5">
                      <div className="mt-0.5">
                        {!elig.allowed ? (
                          <Lock className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                        ) : isChecked ? (
                          <CheckSquare className="w-4 h-4 text-primary dark:text-accent" />
                        ) : (
                          <Square className="w-4 h-4 text-gray-400" />
                        )}
                      </div>
                      <div>
                        <div className="font-heading text-xs font-bold text-primary dark:text-white leading-tight">
                          {v.title}
                        </div>
                        <div className="text-[10px] font-mono text-secondary dark:text-gray-400 mt-0.5">
                          {v.section}
                        </div>

                        {/* Status Badges */}
                        {!elig.allowed && (
                          <span className="inline-flex items-center gap-1 mt-1 text-[9px] font-mono font-bold text-emerald-800 dark:text-emerald-300 bg-emerald-100 dark:bg-emerald-950/60 px-1.5 py-0.5 border border-emerald-500">
                            <ShieldCheck className="w-3 h-3" />
                            VALID IN RTO — LOCKED
                          </span>
                        )}
                        {isExpired && (
                          <span className="inline-flex items-center gap-1 mt-1 text-[9px] font-mono font-black text-danger bg-red-100 dark:bg-red-950/60 px-1.5 py-0.5 border border-danger">
                            <AlertTriangle className="w-3 h-3" />
                            EXPIRED IN RTO (AUTO-LOADED)
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="text-right flex-shrink-0">
                      <span className="font-heading text-base font-bold text-danger">
                        ₹{v.fine}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* ================================================================= */}
          {/* SECTION 2: OFFICER-OBSERVED ROADSIDE VIOLATIONS */}
          {/* ================================================================= */}
          <div className="space-y-3 p-4 bg-white dark:bg-surface border-2 border-primary shadow-brutal-sm">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-2 border-b border-primary/20">
              <div>
                <div className="flex items-center gap-2">
                  <span className="px-2 py-0.5 text-xs font-mono font-black bg-accent text-primary">
                    TYPE 2
                  </span>
                  <span className="font-heading text-sm font-black text-primary dark:text-white uppercase tracking-wider">
                    ON-SPOT ROADSIDE VIOLATIONS (OFFICER-OBSERVED)
                  </span>
                </div>
                <p className="text-xs text-secondary dark:text-gray-400 font-sans mt-0.5">
                  Physical infractions observed in traffic. Select one or more offenses to combine with document penalties.
                </p>
              </div>

              {vehicle && (
                <div className="text-right">
                  <span className="text-[10px] font-mono font-bold bg-primary text-white dark:bg-gray-800 px-2 py-0.5 border border-primary">
                    FILTERED FOR: {vehicleCategory} ({vehicleCategory === '2W' ? 'TWO-WHEELER' : 'FOUR-WHEELER / CAR'})
                  </span>
                </div>
              )}
            </div>

            {/* Informational notification about vehicle-specific rule filtering */}
            {vehicle && hiddenViolations.length > 0 && (
              <div className="p-2.5 bg-blue-50 dark:bg-blue-950/40 border border-blue-400 dark:border-blue-700 text-blue-900 dark:text-blue-200 text-xs font-sans flex items-center gap-2">
                <Info className="w-4 h-4 flex-shrink-0 text-blue-600 dark:text-blue-400" />
                <span>
                  <strong>Vehicle Specific Filtering Active: </strong>
                  {vehicleCategory === '2W' ? (
                    <span>
                      "No Seatbelt" and "Tinted Windows" are hidden because this vehicle is a <strong>Two-Wheeler (2W)</strong>.
                    </span>
                  ) : (
                    <span>
                      "No Helmet" and "Triple Riding" are hidden because this vehicle is a <strong>{vehicleCategory}</strong>.
                    </span>
                  )}
                </span>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
              {roadsideViolations.map((v) => {
                const isChecked = selectedViolationCodes.includes(v.code);
                const is2WOnly = v.applicable_to?.includes('2W') && !v.applicable_to?.includes('ALL');
                const is4WOnly = v.applicable_to?.includes('4W') && !v.applicable_to?.includes('ALL');

                return (
                  <div
                    key={v.code}
                    onClick={() => toggleViolation(v.code)}
                    className={`p-3.5 border-2 transition-all flex items-start justify-between gap-3 cursor-pointer ${
                      isChecked
                        ? 'bg-amber-50 dark:bg-amber-950/40 border-primary dark:border-accent shadow-brutal-sm'
                        : 'bg-white dark:bg-surface border-primary/40 hover:border-primary'
                    }`}
                  >
                    <div className="flex items-start gap-2.5">
                      <div className="mt-0.5">
                        {isChecked ? (
                          <CheckSquare className="w-4 h-4 text-primary dark:text-accent" />
                        ) : (
                          <Square className="w-4 h-4 text-gray-400" />
                        )}
                      </div>
                      <div>
                        <div className="font-heading text-xs font-bold text-primary dark:text-white leading-tight">
                          {v.title}
                        </div>
                        <div className="text-[10px] font-mono text-secondary dark:text-gray-400 mt-0.5">
                          {v.section}
                        </div>

                        {/* Applicability badges */}
                        <div className="flex items-center gap-1.5 mt-1">
                          {is2WOnly && (
                            <span className="text-[9px] font-mono font-bold text-primary bg-accent px-1.5 py-0.2 border border-primary">
                              2-WHEELER ONLY
                            </span>
                          )}
                          {is4WOnly && (
                            <span className="text-[9px] font-mono font-bold text-white bg-primary px-1.5 py-0.2 border border-primary">
                              4W / CAR ONLY
                            </span>
                          )}
                          <span className="text-[9px] font-mono text-secondary dark:text-gray-400 bg-gray-100 dark:bg-gray-800 px-1.5 py-0.2 border border-gray-300 dark:border-gray-700">
                            ROAD TRAFFIC
                          </span>
                        </div>
                      </div>
                    </div>

                    <div className="text-right flex-shrink-0">
                      <span className="font-heading text-base font-bold text-danger">
                        ₹{v.fine}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 pt-2">
          <Input
            label="Checkpoint / Violation Location"
            value={locationName}
            onChange={(e) => setLocationName(e.target.value)}
            required
          />

          <Input
            label="Issued By (Operator Session)"
            value={officer?.name || 'Authorized Operator'}
            disabled
            className="bg-gray-100 dark:bg-gray-800 font-mono font-bold"
          />
        </div>

        <div className="space-y-1.5">
          <label className="text-xs font-bold uppercase tracking-wider text-primary dark:text-gray-200">
            Incident Observations / Notes (Optional)
          </label>
          <textarea
            rows={3}
            placeholder="Add descriptive observations, road conditions, or offender response..."
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            className="w-full bg-white dark:bg-surface border-2 border-primary dark:border-gray-600 p-3 text-sm font-sans outline-none focus:ring-2 focus:ring-accent shadow-brutal-sm"
          />
        </div>

        <div className="pt-4 border-t border-primary/20 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="text-xs font-mono text-secondary dark:text-gray-400">
            {selectedViolationCodes.length > 0 ? (
              <span>
                Consolidating <strong>{selectedViolationCodes.length}</strong> offense(s) into single legal challan.
              </span>
            ) : (
              <span className="text-danger font-bold">Please select at least one offense.</span>
            )}
          </div>

          <div className="flex justify-end gap-3 w-full sm:w-auto">
            <Link to="/challans">
              <Button variant="outline" size="md">CANCEL</Button>
            </Link>
            <Button
              type="submit"
              variant="accent"
              size="md"
              loading={loading}
              disabled={selectedViolationCodes.length === 0}
              icon={Receipt}
              className={selectedViolationCodes.length === 0 ? 'opacity-50 cursor-not-allowed' : 'shadow-brutal-sm'}
            >
              CONFIRM & DISPATCH CHALLAN (₹{totalFineAmount.toLocaleString('en-IN')})
            </Button>
          </div>
        </div>
      </form>

      {/* Instant Post-Generation Settlement Modal */}
      {createdChallan && (
        <Modal
          isOpen={!!createdChallan}
          onClose={() => {
            setCreatedChallan(null);
            navigate('/dashboard');
          }}
          title={`INSTANT SETTLEMENT — ${createdChallan.challan_number || createdChallan.id}`}
          maxWidth="max-w-xl"
        >
          <div className="space-y-5 font-sans">
            {/* Summary Strip */}
            <div className="p-4 bg-surface dark:bg-surface-dark border-2 border-primary flex items-start justify-between gap-4">
              <div className="space-y-1">
                <div className="text-[11px] font-mono text-secondary dark:text-gray-400">
                  VEHICLE REGISTRATION
                </div>
                <div className="font-heading text-2xl font-black tracking-wider text-primary dark:text-white">
                  {createdChallan.registration_number}
                </div>
                <div className="text-xs font-sans text-secondary dark:text-gray-300">
                  {createdChallan.violation_title}
                </div>
                <div className="text-[11px] font-mono text-gray-500">
                  Challan ID: {createdChallan.challan_number || createdChallan.id}
                </div>
              </div>

              <div className="text-right space-y-2 flex-shrink-0">
                <div>
                  <div className="text-[10px] font-mono text-gray-500 uppercase">FINE PAYABLE</div>
                  <div className="font-heading text-3xl font-black text-danger">
                    ₹{Number(createdChallan.fine_amount || 0).toLocaleString('en-IN')}
                  </div>
                </div>
                <Badge variant={createdChallan.payment_status === 'paid' ? 'paid' : 'expired'} size="sm">
                  {createdChallan.payment_status}
                </Badge>
              </div>
            </div>

            {/* Scannable UPI QR Code */}
            <div className="p-4 border-2 border-dashed border-primary bg-white dark:bg-surface flex flex-col sm:flex-row items-center gap-4">
              <div className="w-32 h-32 bg-white border-2 border-primary p-1.5 flex items-center justify-center flex-shrink-0">
                {!qrError && !createdChallan.is_mock ? (
                  <img
                    src={`${apiClient.defaults.baseURL}/challans/${createdChallan.id}/qr`}
                    alt="UPI Payment QR Code"
                    onError={() => setQrError(true)}
                    className="w-full h-full object-contain"
                  />
                ) : (
                  <QrCode className="w-24 h-24 text-primary" />
                )}
              </div>
              <div className="space-y-1.5 text-center sm:text-left">
                <div className="text-xs font-heading font-black uppercase tracking-wider text-primary dark:text-white">
                  SCAN UPI QR TO COLLECT SPOT PAYMENT
                </div>
                <p className="text-xs text-secondary dark:text-gray-300 leading-relaxed">
                  Show this QR code to the driver for immediate UPI settlement, or defer payment with a 15-day due date notice.
                </p>
                <div className="text-[10px] font-mono text-gray-500 break-all bg-gray-100 dark:bg-gray-800 px-2 py-1 border border-gray-300 dark:border-gray-700">
                  {`upi://pay?pa=echallan.gov@sbi&pn=ROADGUARD&am=${Number(createdChallan.fine_amount || 0).toFixed(2)}&cu=INR&tn=${createdChallan.challan_number || createdChallan.id}`}
                </div>
              </div>
            </div>

            {/* SMS Phone Input */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3 bg-gray-50 dark:bg-surface-dark border border-primary/40">
              <label className="text-xs font-mono font-bold text-primary dark:text-gray-200 whitespace-nowrap">
                DRIVER MOBILE (FOR SMS NOTICE):
              </label>
              <input
                type="text"
                placeholder="10-digit mobile number"
                value={smsPhone}
                onChange={(e) => setSmsPhone(e.target.value)}
                className="px-3 py-1.5 border border-primary text-xs font-mono w-full sm:w-52 bg-white dark:bg-surface text-primary dark:text-white"
              />
            </div>

            {settlementFeedback && (
              <div
                className={`p-3 border-2 text-xs font-mono font-bold flex items-center gap-2 ${
                  settlementFeedback.type === 'success'
                    ? 'bg-green-50 border-success text-success dark:bg-green-950/60 dark:text-green-300'
                    : settlementFeedback.type === 'warning'
                    ? 'bg-amber-50 border-warning text-amber-800 dark:bg-amber-950/60 dark:text-amber-300'
                    : 'bg-red-50 border-danger text-danger dark:bg-red-950/60 dark:text-red-300'
                }`}
              >
                {settlementFeedback.type === 'success' ? (
                  <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
                ) : (
                  <AlertCircle className="w-4 h-4 flex-shrink-0" />
                )}
                <span>{settlementFeedback.message}</span>
              </div>
            )}

            {/* Settlement Actions */}
            {createdChallan.payment_status !== 'paid' ? (
              <div className="flex flex-col sm:flex-row gap-3 pt-2 border-t border-primary/20">
                <Button
                  type="button"
                  variant="accent"
                  size="md"
                  loading={settlingPayment}
                  onClick={handleConfirmSpotPayment}
                  icon={CheckCircle2}
                  className="flex-1 shadow-brutal-sm"
                >
                  CONFIRM SPOT PAYMENT (MARK PAID)
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="md"
                  loading={deferringPayment}
                  onClick={handleDeferAndNotify}
                  icon={Clock}
                  className="flex-1"
                >
                  DEFER PAYMENT (UNPAID)
                </Button>
              </div>
            ) : (
              <div className="flex flex-wrap gap-2.5 pt-2 border-t border-primary/20 justify-between">
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    icon={Download}
                    onClick={() => challanService.downloadReceipt(createdChallan.id)}
                  >
                    DOWNLOAD PDF
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    icon={Send}
                    loading={deferringPayment}
                    onClick={handleSendPaidSms}
                  >
                    SEND PAID SMS
                  </Button>
                </div>
                <Button
                  type="button"
                  variant="primary"
                  size="sm"
                  icon={CheckCircle2}
                  onClick={() => {
                    setCreatedChallan(null);
                    navigate('/dashboard');
                  }}
                >
                  DONE — GO TO DASHBOARD
                </Button>
              </div>
            )}
          </div>
        </Modal>
      )}
    </div>
  );
}
