# SchoolPay Frontend Skill
# Place at project root. Upload at the start of any frontend-heavy session.
# Last updated: Session 8

---

## Project Structure

```
school-dashboard/src/
├── App.jsx                    ← routes, auth guards
├── main.jsx                   ← initSentry() + <ErrorBoundary> + ReactDOM.createRoot
├── index.css                  ← global styles, CSS variables, scrollbar, base resets
├── lib/
│   └── sentry.js              ← initSentry, setSentrySchoolContext, clearSentryContext
├── components/
│   ├── ClassBreakdown.jsx     ← standalone data component
│   ├── layout/                ← shell components (sidebar, topbar, page wrapper)
│   └── ui/                    ← reusable primitives (button, badge, modal, skeleton, etc.)
└── pages/
    ├── Approvals.jsx          ← bank transfer approval queue
    ├── DailyCollection.jsx    ← bursar end-of-day report
    ├── Dashboard.jsx          ← KPI cards + summary
    ├── Debtors.jsx            ← defaulters list + SMS blast
    ├── FeeStructure.jsx       ← fee template management
    ├── Invoices.jsx           ← invoice list + generation
    ├── Login.jsx              ← auth page
    ├── Payments.jsx           ← payment recording
    ├── PayPage.jsx            ← public parent payment page (tokenized, no auth)
    ├── Promote.jsx            ← student promotion between terms
    ├── Setup.jsx              ← school setup (sessions, terms, classes)
    ├── Students.jsx           ← student list + bulk import
    └── Users.jsx              ← staff user management

super-admin/src/
├── App.jsx
├── main.jsx
└── pages/                     ← platform admin pages (schools, subscriptions, analytics)
```

---

## Design System

### Color Tokens (CSS variables in index.css)

```css
/* Core palette */
--navy-950:  #080e1a;
--navy-900:  #0d1526;
--navy-800:  #121e36;
--navy-700:  #1a2a4a;
--navy-600:  #243655;
--navy-500:  #2e4268;

--gold-400:  #e8c97a;
--gold-500:  #d4a843;
--gold-600:  #b88a2a;

--slate-100: #f0f4f8;
--slate-200: #e2e8f0;
--slate-400: #94a3b8;
--slate-500: #64748b;
--slate-600: #475569;

--success:   #22c55e;
--warning:   #f59e0b;
--danger:    #ef4444;
--info:      #3b82f6;

/* Semantic */
--bg-base:       var(--navy-950);
--bg-surface:    var(--navy-900);
--bg-elevated:   var(--navy-800);
--bg-hover:      var(--navy-700);
--border:        rgba(255,255,255,0.07);
--border-accent: rgba(212,168,67,0.3);
--text-primary:  #f0f4f8;
--text-secondary: #94a3b8;
--text-muted:    #64748b;
--accent:        var(--gold-500);
--accent-light:  var(--gold-400);
```

### Typography

```css
/* Display / large numbers (KPI amounts) */
--font-display: 'Playfair Display', Georgia, serif;
/* Body / UI labels / tables */
--font-body: 'DM Sans', system-ui, sans-serif;

/* Always enable tabular numbers on financial figures */
.financial { font-variant-numeric: tabular-nums; }
```

### Spacing & Radius

```
Card padding:    20px–24px
Table cell:      14px 16px
Border radius:   8px (button), 10px (card), 12px (large card)
Gap (grid):      16px standard, 24px between sections
```

---

## Component Patterns

### Page Shell

Every authenticated page uses the same layout wrapper from `components/layout/`.
Pages never define their own header or sidebar — that lives in the layout component.

```jsx
// Pattern used in every page
export default function Students() {
  return (
    <PageShell title="Students" action={<Button>Add Student</Button>}>
      {/* page content */}
    </PageShell>
  );
}
```

### Loading States — Skeleton Required

Every component that fetches data MUST show a skeleton, never a spinner.
Skeleton dimensions must match the real content exactly to prevent layout shift.

```jsx
// CORRECT
if (loading) return <StudentTableSkeleton rows={10} />;

// WRONG — never use a spinner for data fetching
if (loading) return <Spinner />;
```

### Error States

```jsx
if (error) return (
  <EmptyState
    icon="⚠️"
    title="Could not load students"
    message={error.message}
    action={<Button onClick={refetch}>Try Again</Button>}
  />
);
```

### Empty States

```jsx
if (!data.length) return (
  <EmptyState
    icon="👥"
    title="No students yet"
    message="Add your first student to get started."
    action={<Button onClick={openAdd}>Add Student</Button>}
  />
);
```

---

## Data Fetching Pattern

All API calls use a consistent pattern. Fill in whether you use React Query,
SWR, or custom hooks — this section needs to be completed:

```jsx
// TODO: Confirm your data fetching approach
// Option A: Custom hook pattern (fill in your actual hook)
const { data, loading, error, refetch } = useStudents(termId);

// Option B: React Query (if installed)
const { data, isLoading, error } = useQuery(['students', termId], fetchStudents);

// API base URL always from environment
const API = import.meta.env.VITE_API_URL; // https://api.schoolpay.com.ng
```

### API Response Shape

All backend responses follow this shape — always unwrap `data`:

```javascript
// Success
{ success: true, message: "...", data: { ... } }

// List / paginated
{ success: true, data: [...], total: 287, page: 1, page_size: 50, total_pages: 6 }

// Error
{ success: false, message: "...", detail: "..." }
```

---

## Financial Display Rules

These apply to every number that represents money:

```jsx
// Format: ₦ + comma-separated, 2 decimal places
const formatCurrency = (amount) =>
  '₦' + Number(amount).toLocaleString('en-NG', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  });

// Tabular nums on ALL financial figures — prevents column jitter
<td style={{ fontVariantNumeric: 'tabular-nums' }}>
  {formatCurrency(invoice.balance)}
</td>

// Color coding (consistent across all pages)
// Paid / success amounts  → var(--color-success)  #10B981
// Unpaid / danger amounts → var(--color-danger)   #EF4444
// Partial amounts         → var(--color-warning)  #F59E0B
// Neutral amounts         → var(--color-text-secondary)
```

---

## Payment Button Rules (Optimistic UI)

Payment triggers (record cash, approve transfer, send SMS blast) must:
1. Show a "Processing..." state immediately on click
2. Disable the button to prevent double-submission
3. Never rely on network response before showing feedback

```jsx
const [processing, setProcessing] = useState(false);

const handleRecordPayment = async () => {
  setProcessing(true);           // immediate — before any await
  try {
    await recordPayment(data);
    toast.success('Payment recorded');
  } catch (err) {
    toast.error(err.message);
  } finally {
    setProcessing(false);
  }
};

<Button disabled={processing} onClick={handleRecordPayment}>
  {processing ? 'Recording...' : 'Record Payment'}
</Button>
```

---

## Table Pattern

All data tables follow this structure. Never use a third-party table library.

```jsx
<div style={{ background: 'var(--color-bg-card)', borderRadius: 12, overflow: 'hidden', border: '1px solid var(--color-border)' }}>
  <table style={{ width: '100%', borderCollapse: 'collapse' }}>
    <thead>
      <tr style={{ borderBottom: '1px solid var(--color-border)' }}>
        <th style={{ padding: '12px 16px', textAlign: 'left', fontSize: 11,
                     color: 'var(--color-text-muted)', textTransform: 'uppercase',
                     letterSpacing: '0.08em', fontWeight: 600 }}>
          Student
        </th>
        {/* right-align all numeric columns */}
        <th style={{ textAlign: 'right', ... }}>Balance</th>
      </tr>
    </thead>
    <tbody>
      {rows.map((row, i) => (
        <tr key={row.id} style={{
          borderBottom: '1px solid var(--color-border)',
          background: i % 2 === 0 ? 'transparent' : 'var(--color-bg-hover)',
          transition: 'background 0.15s',
        }}>
          <td style={{ padding: '14px 16px' }}>{row.name}</td>
        </tr>
      ))}
    </tbody>
  </table>
</div>
```

---

## Modal Pattern

```jsx
// Modals use a fixed overlay with backdrop blur
// Never use a modal library — inline implementation only

function ConfirmModal({ title, message, onConfirm, onClose }) {
  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 1000,
      background: 'rgba(0,0,0,0.7)',
      backdropFilter: 'blur(4px)',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
    }}>
      <div style={{
        background: 'var(--color-bg-card)',
        border: '1px solid var(--color-border)',
        borderRadius: 16, padding: 32, width: 400, maxWidth: '90vw',
      }}>
        {/* content */}
      </div>
    </div>
  );
}
```

---

## Motion & Animation Rules

```css
/* Respect prefers-reduced-motion — MANDATORY */
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }
}

/* Only CSS transitions — no Framer Motion, no GSAP */
/* Allowed transitions */
.card       { transition: background 0.15s ease; }
.button     { transition: opacity 0.15s ease, transform 0.1s ease; }
.fade-in    { animation: fadeUp 0.3s ease forwards; }

@keyframes fadeUp {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: translateY(0); }
}
```

---

## Role-Based UI Rules

```jsx
// Import permissions helper
import { can } from '../lib/permissions';

// Usage — hide financial data from teachers
{can(user, 'view_financial_data') && (
  <div className="stats-grid">...</div>
)}

// Role capabilities (from permissions.js in lib/)
// school_admin  → all capabilities
// bursar        → view_financial_data, record_payments, approve_transfers, send_sms
// staff         → view_students, view_invoices
// teacher       → view_students ONLY — no financial data visible anywhere
```

---

## Form Pattern

```jsx
// Controlled inputs — always show validation state
// Never use a form library (react-hook-form, formik) — native controlled inputs only
// TODO: Confirm if you have a shared Input component in components/ui/

const [form, setForm] = useState({ amount: '', narration: '' });
const [errors, setErrors] = useState({});

const validate = () => {
  const e = {};
  if (!form.amount || isNaN(form.amount)) e.amount = 'Enter a valid amount';
  if (!form.narration) e.narration = 'Narration is required';
  setErrors(e);
  return Object.keys(e).length === 0;
};
```

---

## Status Badge Pattern

```jsx
// Consistent badge across all pages — invoice status, payment status
const statusConfig = {
  paid:     { label: 'Paid',     bg: '#064E3B33', color: '#10B981' },
  partial:  { label: 'Partial',  bg: '#78350F33', color: '#F59E0B' },
  unpaid:   { label: 'Unpaid',   bg: '#7F1D1D33', color: '#EF4444' },
  waived:   { label: 'Waived',   bg: '#1E3A5F33', color: '#6366F1' },
};

function StatusBadge({ status }) {
  const config = statusConfig[status] || statusConfig.unpaid;
  return (
    <span style={{
      background: config.bg, color: config.color,
      padding: '4px 10px', borderRadius: 6,
      fontSize: 12, fontWeight: 700,
    }}>
      {config.label}
    </span>
  );
}
```

---

## What Needs to Be Filled In

These sections have TODOs that only you can answer — fill them in and recommit:

1. **Actual font names** — display font and body font used in the app
2. **Actual accent color** — your brand primary color hex
3. **Data fetching approach** — custom hooks, React Query, or SWR?
4. **components/ui/ inventory** — list the shared primitives that exist there
5. **components/layout/ inventory** — what's in the layout folder exactly?
6. **Auth storage** — where is the JWT stored? (httpOnly cookie, memory, context?)
7. **Toast/notification library** — how do you show success/error messages?

---

## Anti-Patterns (Never Do These)

```
❌ Never put school_id in request body — always from JWT / auth context
❌ Never use localStorage for auth tokens
❌ Never use spinner for data fetching — skeleton only
❌ Never use Framer Motion or heavy animation libraries
❌ Never show financial data to teacher role
❌ Never allow double-submission on payment buttons
❌ Never hardcode API URLs — always import.meta.env.VITE_API_URL
❌ Never use a third-party table library (react-table etc.)
❌ Never use a third-party modal library
❌ Never use percentages for amounts — always format with formatCurrency()
```
