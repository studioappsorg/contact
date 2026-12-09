/** Shapes returned by the Contact API (the parts the web app uses). */

export interface User {
  id: string;
  email: string;
  name: string;
  created_at: string;
  last_login_at: string | null;
  is_admin: boolean;
}

export type Role = 'owner' | 'user';

export interface AccountSummary {
  id: string;
  name: string;
  status: 'active' | 'suspended';
  role: Role;
}

export interface Session {
  user: User;
  csrf_token: string;
  accounts: AccountSummary[];
  account: AccountSummary | null;
}

export interface AuthStatus {
  setup_required: boolean;
  /** Behind StudioHub: no setup or login screens here. */
  hub?: boolean;
  user: Session | null;
}

export interface Member {
  id: string;
  email: string;
  name: string;
  role: Role;
  created_at: string;
  last_login_at: string | null;
  /** False for someone StudioHub no longer gives Contact: their records keep their name. */
  active?: boolean;
}

export interface AdminAccount {
  id: string;
  name: string;
  status: 'active' | 'suspended';
  created_at: string;
  owners: string[];
  logins: number;
  contacts: number;
  bytes: number;
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string;
  last_used_at: string | null;
}

export interface EmailEntry {
  email: string;
  label: string;
  is_primary: boolean;
}

export interface PhoneEntry {
  phone: string;
  label: string;
  is_primary: boolean;
}

export interface Address {
  label: string;
  line1: string;
  line2: string;
  city: string;
  region: string;
  postcode: string;
  country: string;
}

export interface StageRef {
  id: string;
  name: string;
  colour: string;
}

export interface Stage extends StageRef {
  position: number;
  people: number;
}

export interface Tag {
  id: string;
  name: string;
  people: number;
  organisations: number;
}

export type FieldType = 'text' | 'number' | 'date' | 'choice' | 'yesno';
export type FieldValue = string | number | boolean | null;

export interface CustomField {
  id: string;
  entity: 'person' | 'organisation';
  key: string;
  label: string;
  type: FieldType;
  options: string[];
  position: number;
  archived: boolean;
}

export interface Consent {
  do_not_contact: boolean;
  do_not_email: boolean;
  marketing_consent: 'unknown' | 'granted' | 'withdrawn';
  updated_at: string | null;
  can_email: boolean;
}

export interface ConsentChange {
  field: 'do_not_contact' | 'do_not_email' | 'marketing_consent';
  value: string;
  source: string;
  origin: string;
  user_name: string;
  at: string;
}

export interface OrgRef {
  id: string;
  name: string;
  role: string;
}

export interface PersonSummary {
  stage: StageRef | null;
  tags: string[];
  organisation: OrgRef | null;
  do_not_contact: boolean;
  last_activity_at: string | null;
  id: string;
  name: string;
  first_name: string;
  last_name: string;
  job_title: string;
  primary_email: string | null;
  primary_phone: string | null;
  owner_user_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface Person {
  id: string;
  name: string;
  first_name: string;
  last_name: string;
  display_name: string;
  job_title: string;
  timezone: string;
  notes: string;
  owner_user_id: string | null;
  source: string;
  emails: EmailEntry[];
  phones: PhoneEntry[];
  addresses: Address[];
  primary_email: string | null;
  primary_phone: string | null;
  stage: StageRef | null;
  tags: string[];
  fields: Record<string, FieldValue>;
  organisations: OrgRef[];
  consent: Consent;
  last_activity_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface OrgMember {
  id: string;
  name: string;
  job_title: string;
  role: string;
  primary_email: string | null;
  primary_phone: string | null;
}

export interface OrganisationSummary {
  id: string;
  name: string;
  website: string;
  phone: string;
  email: string;
  owner_user_id: string | null;
  people: number;
  tags: string[];
  created_at: string;
  updated_at: string;
}

export interface Organisation {
  id: string;
  name: string;
  website: string;
  phone: string;
  email: string;
  notes: string;
  owner_user_id: string | null;
  source: string;
  addresses: Address[];
  tags: string[];
  fields: Record<string, FieldValue>;
  people: OrgMember[];
  created_at: string;
  updated_at: string;
}

export interface HistoryEntry {
  id: string;
  action: string;
  changes: Record<string, [unknown, unknown]>;
  user_id: string | null;
  user_name: string;
  at: string;
}

export interface GeneralSettings {
  timezone: string;
  currency: string;
  week_starts: number;
  date_format: '' | 'dmy' | 'mdy' | 'ymd';
}

export interface AccountSettings {
  general: GeneralSettings;
  role_names: Record<Role, string>;
  /** Fields StudioHub looks after, with where in the hub to change each. */
  locked: Record<string, string>;
}

export type ActivityType = 'note' | 'call' | 'meeting' | 'email' | 'task' | 'system' | 'external';

export interface Activity {
  id: string;
  type: ActivityType;
  subject: string;
  body: string;
  occurred_at: string;
  duration_minutes: number | null;
  direction: 'in' | 'out' | null;
  person: { id: string; name: string } | null;
  organisation: { id: string; name: string } | null;
  deal: { id: string; title: string } | null;
  user_id: string | null;
  user_name: string;
  source_app: string;
  source_url: string;
  payload: Record<string, unknown>;
  editable: boolean;
  created_at: string;
  updated_at: string;
}

export type TaskState = 'overdue' | 'today' | 'upcoming' | 'undated' | 'done';

export interface Task {
  id: string;
  title: string;
  notes: string;
  due_date: string | null;
  due_time: string | null;
  due_at: string | null;
  priority: 'low' | 'normal' | 'high';
  status: 'open' | 'done';
  state: TaskState;
  assignee_user_id: string | null;
  person: { id: string; name: string } | null;
  organisation: { id: string; name: string } | null;
  deal: { id: string; title: string } | null;
  source: string;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SmtpSettings {
  host: string;
  port: number;
  username: string;
  security: 'starttls' | 'tls' | 'none';
  from_name: string;
  from_email: string;
  password_set: boolean;
  configured: boolean;
  /** Behind StudioHub: whether the hub sends Contact's own email, and from what address. */
  hub: { through_hub: boolean; change_url: string; from_name: string; from_email: string };
}

export interface PipelineStage {
  id: string;
  name: string;
  position: number;
  probability: number;
  kind: 'open' | 'won' | 'lost';
  deals: number;
  total: number;
}

export interface Deal {
  id: string;
  title: string;
  person: { id: string; name: string } | null;
  organisation: { id: string; name: string } | null;
  value: number;
  currency: string;
  expected_close: string | null;
  stage: { id: string; name: string; kind: 'open' | 'won' | 'lost'; probability: number } | null;
  position: number;
  owner_user_id: string | null;
  status: 'open' | 'won' | 'lost';
  lost_reason: string;
  notes: string;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface BoardColumn extends Omit<PipelineStage, 'deals'> {
  deals: Deal[];
  count: number;
}

export interface FilterRule {
  field: string;
  op: string;
  value?: unknown;
}

export interface FilterDefinition {
  match: 'all' | 'any';
  rules: FilterRule[];
}

export interface SavedFilter {
  id: string;
  name: string;
  definition: FilterDefinition;
  q: string;
  order: string;
  shared: boolean;
  owner_user_id: string | null;
}

export interface ImportUpload {
  id: string;
  filename: string;
  rows: number;
  headers: string[];
  sample: string[][];
  mapping: Record<string, string>;
  targets: Record<string, string>;
}

export interface ImportResult {
  rows: number;
  created: number;
  updated: number;
  skipped: number;
  problems: Array<{ row: number; error: string }>;
  dry_run: boolean;
}

export interface SearchResults {
  people: PersonSummary[];
  organisations: Array<{ id: string; name: string; website: string }>;
  deals: Array<{ id: string; title: string; status: string }>;
  notes: Array<{ id: string; type: string; subject: string; snippet: string; occurred_at: string; person_id: string | null; organisation_id: string | null; deal_id: string | null; person_name: string | null }>;
}

export interface MailAccount {
  configured: boolean;
  /** Behind StudioHub: it sends their emails, and replies come to from_email. */
  through_hub?: boolean;
  use_shared: boolean;
  host?: string;
  port: number;
  username?: string;
  security: 'starttls' | 'tls' | 'none';
  from_name?: string;
  from_email?: string;
  signature?: string;
  bcc_self?: boolean;
  imap_host?: string;
  imap_port: number;
  imap_username?: string;
  imap_folder: string;
  imap_checked_at?: string | null;
  imap_error?: string;
  reads_replies?: boolean;
  password_set: boolean;
  imap_password_set: boolean;
  presets: Record<string, { host: string; port: number; security: string; imap_host?: string }>;
}

export interface Snippet {
  id: string;
  name: string;
  subject: string;
  body: string;
  shared: boolean;
  owner_user_id: string | null;
}

export interface EmailMessage {
  id: string;
  direction: 'in' | 'out';
  from: string;
  to: string[];
  cc: string[];
  subject: string;
  body: string;
  message_id: string;
  thread_id: string;
  status: 'sent' | 'failed' | 'received';
  error: string;
  at: string;
}

export type StepType = 'email' | 'task' | 'series_add' | 'series_wait';

export interface SequenceStep {
  id: string;
  position: number;
  type: StepType;
  delay_days: number;
  delay_basis: 'previous' | 'enrolment';
  send_time: string;
  skip_weekends: boolean;
  send_mode: 'review' | 'auto';
  subject: string;
  body: string;
  task_title: string;
  series_id: string;
}

export interface Sequence {
  id: string;
  name: string;
  description: string;
  status: 'active' | 'paused' | 'archived';
  owner_user_id: string | null;
  stop_on_reply: boolean;
  stop_on_deal_closed: boolean;
  hours_start: number;
  hours_end: number;
  steps: SequenceStep[];
  stats: { enrolled: number; active: number; completed: number; stopped: number; stopped_by: Record<string, number>; reply_rate: number };
}

export interface EnrolmentStep {
  id: string;
  position: number;
  type: StepType;
  send_mode: 'review' | 'auto';
  scheduled_at: string;
  status: 'scheduled' | 'due' | 'sent' | 'done' | 'skipped' | 'failed' | 'cancelled' | 'waiting';
  subject: string;
  body: string;
  task_title: string;
  edited: boolean;
  error: string;
  completed_at: string | null;
}

export interface Enrolment {
  id: string;
  sequence: { id: string; name: string };
  person: { id: string; name: string; email: string | null };
  deal_id: string | null;
  sender_user_id: string;
  status: 'active' | 'paused' | 'completed' | 'stopped';
  stop_reason: string;
  started_at: string;
  finished_at: string | null;
  steps: EnrolmentStep[];
}

export interface QueueItem {
  id: string;
  enrolment_id: string;
  status: 'due' | 'failed';
  error: string;
  scheduled_at: string;
  subject: string;
  body: string;
  step_number: number;
  steps: number;
  sequence: { id: string; name: string };
  person: { id: string; name: string; email: string | null; organisation: string | null };
  deal_id: string | null;
}
