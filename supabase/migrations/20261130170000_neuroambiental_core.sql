-- NEUROAMBIENTAL IA · esquema central en Supabase (réplica de la base local SQLite).
-- Los id son los mismos que en local (32 hex): la sincronización es un upsert idempotente.
-- Escritura: SOLO el backend con la clave secreta (no hay políticas de INSERT/UPDATE/DELETE).
-- Lectura: usuarios de Supabase Auth vinculados a un perfil, según su rol (lector < analista < admin).

create extension if not exists postgis with schema extensions;
create schema if not exists private;

-- ───────────── Identidad y auditoría ─────────────
create table public.roles (
  key text primary key check (key in ('lector', 'analista', 'admin')),
  name text not null,
  description text not null default ''
);
insert into public.roles (key, name, description) values
  ('lector', 'Usuario de consulta', 'Solo lectura de datos publicados'),
  ('analista', 'Analista / investigador autorizado', 'Lectura de experimentos, ejecuciones y evaluaciones'),
  ('admin', 'Administrador', 'Acceso completo, auditoría y perfiles');

create table public.profiles (
  id text primary key,                                   -- id del usuario local
  auth_user_id uuid unique references auth.users (id) on delete set null,
  username text not null unique,
  full_name text not null default '',
  role_key text not null references public.roles (key),
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  synced_at timestamptz not null default now()
);

-- Nivel del usuario autenticado (0 si no tiene perfil activo). En esquema no expuesto.
create or replace function private.role_level() returns integer
language sql stable security definer set search_path = '' as $$
  select coalesce((
    select case p.role_key when 'admin' then 3 when 'analista' then 2 when 'lector' then 1 else 0 end
    from public.profiles p
    where p.auth_user_id = (select auth.uid()) and p.is_active
  ), 0);
$$;
revoke all on function private.role_level() from public, anon;
grant usage on schema private to authenticated;
grant execute on function private.role_level() to authenticated;

create table public.audit_logs (
  id text primary key,
  at timestamptz not null,
  user_id text references public.profiles (id) on delete set null,
  action text not null,
  target_type text not null default '',
  target_id text not null default '',
  success boolean not null default true,
  details jsonb not null default '{}'::jsonb,
  synced_at timestamptz not null default now()
);
create index audit_logs_at_idx on public.audit_logs (at desc);
create index audit_logs_action_idx on public.audit_logs (action);
create index audit_logs_user_idx on public.audit_logs (user_id);

-- ───────────── Territorio y fuentes ─────────────
create table public.sources (
  id text primary key,
  name text not null unique,
  kind text not null,
  url text not null default '',
  license text not null default 'desconocida',
  terms_reviewed boolean not null default false,
  notes text not null default '',
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);

create table public.territories (
  id text primary key,
  name text not null,
  country_code text not null default 'PE',
  level text not null default 'area_personalizada',
  parent_id text references public.territories (id) on delete set null,
  geometry jsonb,                                       -- GeoJSON EPSG:4326 (copia fiel del local)
  geom extensions.geometry(Geometry, 4326),            -- derivado por trigger para consultas PostGIS
  description text not null default '',
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index territories_parent_idx on public.territories (parent_id);
create index territories_geom_idx on public.territories using gist (geom);

create or replace function private.territory_geom() returns trigger
language plpgsql set search_path = '' as $$
begin
  if new.geometry is null then
    new.geom := null;
  else
    begin
      new.geom := extensions.st_setsrid(extensions.st_geomfromgeojson(new.geometry::text), 4326);
    exception when others then
      new.geom := null;                                 -- GeoJSON inválido: se conserva el original
    end;
  end if;
  return new;
end $$;
create trigger territories_geom before insert or update of geometry on public.territories
  for each row execute function private.territory_geom();

create table public.coordinates (
  id text primary key,
  territory_id text references public.territories (id) on delete cascade,
  label text not null default '',
  latitude double precision not null check (latitude between -90 and 90),
  longitude double precision not null check (longitude between -180 and 180),
  elevation_m double precision,
  crs text not null default 'EPSG:4326',
  geom extensions.geometry(Point, 4326) generated always as
    (extensions.st_setsrid(extensions.st_makepoint(longitude, latitude), 4326)) stored,
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index coordinates_territory_idx on public.coordinates (territory_id);
create index coordinates_geom_idx on public.coordinates using gist (geom);

-- ───────────── NEURODATA: registros, versiones, sensores ─────────────
create table public.data_records (
  id text primary key,
  source_id text not null references public.sources (id),
  data_type text not null,
  title text not null default '',
  territory_id text references public.territories (id) on delete set null,
  latitude double precision,
  longitude double precision,
  geom extensions.geometry(Point, 4326) generated always as (
    case when latitude is not null and longitude is not null
      then extensions.st_setsrid(extensions.st_makepoint(longitude, latitude), 4326) end) stored,
  bbox jsonb,
  observed_at timestamptz,
  received_at timestamptz not null,
  unit text not null default '',
  value double precision,
  file_format text not null default '',
  validation_status text not null default 'pendiente' check (validation_status in ('pendiente', 'valido', 'invalido')),
  validation_messages jsonb not null default '[]'::jsonb,
  quality text not null default 'sin_evaluar',
  provenance text not null default '',
  is_simulated boolean not null,                         -- los datos simulados SIEMPRE quedan marcados
  file_path text,
  file_size bigint,
  sha256 text check (sha256 is null or sha256 ~ '^[0-9a-f]{64}$'),
  extra jsonb not null default '{}'::jsonb,
  created_by text references public.profiles (id) on delete set null,
  synced_at timestamptz not null default now()
);
create index data_records_type_idx on public.data_records (data_type);
create index data_records_source_idx on public.data_records (source_id);
create index data_records_territory_idx on public.data_records (territory_id);
create index data_records_created_by_idx on public.data_records (created_by);
create index data_records_received_idx on public.data_records (received_at desc);
create index data_records_geom_idx on public.data_records using gist (geom);

create table public.dataset_versions (
  id text primary key,
  data_record_id text not null references public.data_records (id) on delete cascade,
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  file_size bigint,
  provenance text not null default '',
  manifest jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique (data_record_id, sha256)
);

create table public.sensors (
  id text primary key,
  name text not null,
  kind text not null,
  latitude double precision,
  longitude double precision,
  territory_id text references public.territories (id) on delete set null,
  is_active boolean not null default true,
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index sensors_territory_idx on public.sensors (territory_id);

create table public.measurements (
  id text primary key,
  sensor_id text references public.sensors (id) on delete cascade,
  data_record_id text references public.data_records (id) on delete cascade,
  variable text not null,
  value double precision not null,
  unit text not null default '',
  observed_at timestamptz not null,
  is_simulated boolean not null,
  synced_at timestamptz not null default now()
);
create index measurements_sensor_idx on public.measurements (sensor_id, observed_at);
create index measurements_record_idx on public.measurements (data_record_id);

-- ───────────── Eventos, alertas experimentales y verificaciones ─────────────
create table public.events (
  id text primary key,
  event_type text not null,
  title text not null,
  description text not null default '',
  latitude double precision,
  longitude double precision,
  geom extensions.geometry(Point, 4326) generated always as (
    case when latitude is not null and longitude is not null
      then extensions.st_setsrid(extensions.st_makepoint(longitude, latitude), 4326) end) stored,
  occurred_at timestamptz,
  source_name text not null default '',
  is_simulated boolean not null,
  created_by text references public.profiles (id) on delete set null,
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index events_type_idx on public.events (event_type);
create index events_occurred_idx on public.events (occurred_at desc);
create index events_created_by_idx on public.events (created_by);
create index events_geom_idx on public.events using gist (geom);

create table public.alerts (
  id text primary key,
  title text not null,
  description text not null default '',
  module_key text not null default 'alerts',
  level text not null check (level in ('bajo', 'medio', 'alto')),
  alert_kind text not null default 'experimental' check (alert_kind = 'experimental'),  -- nunca oficial
  latitude double precision,
  longitude double precision,
  geom extensions.geometry(Point, 4326) generated always as (
    case when latitude is not null and longitude is not null
      then extensions.st_setsrid(extensions.st_makepoint(longitude, latitude), 4326) end) stored,
  evidence text not null default '',
  source_name text not null,
  observed_at timestamptz,
  uncertainty text not null,
  validation_status text not null default 'no_validada'
    check (validation_status in ('no_validada', 'en_revision', 'validada', 'descartada')),
  event_id text references public.events (id) on delete set null,
  is_simulated boolean not null,
  created_by text references public.profiles (id) on delete set null,
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index alerts_status_idx on public.alerts (validation_status);
create index alerts_event_idx on public.alerts (event_id);
create index alerts_created_by_idx on public.alerts (created_by);
create index alerts_created_idx on public.alerts (created_at desc);
create index alerts_geom_idx on public.alerts using gist (geom);

create table public.alert_followups (                    -- verificaciones e historial de cada alerta
  id text primary key,
  alert_id text not null references public.alerts (id) on delete cascade,
  note text not null,
  new_status text,
  created_by text references public.profiles (id) on delete set null,
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index alert_followups_alert_idx on public.alert_followups (alert_id);
create index alert_followups_created_by_idx on public.alert_followups (created_by);

-- ───────────── Modelos, ejecuciones (experiment runs) y métricas ─────────────
create table public.ai_models (                          -- Model Registry
  id text primary key,
  name text not null,
  module_key text not null,
  algorithm text not null default '',
  version text not null default '0.0.0',
  status text not null default 'planificado'
    check (status in ('planificado', 'en_entrenamiento', 'entrenado', 'validado', 'retirado')),
  metrics jsonb not null default '{}'::jsonb,
  dataset_description text not null default '',
  artifact_path text,
  task text,
  target text,
  features jsonb not null default '[]'::jsonb,
  dataset_record_id text references public.data_records (id) on delete set null,
  trained_with_simulated boolean not null default false,
  artifact_sha256 text,
  trained_at timestamptz,
  validation_evidence text not null default '',
  validated_by text references public.profiles (id) on delete set null,
  created_at timestamptz not null,
  synced_at timestamptz not null default now(),
  -- un modelo «validado» exige evidencia escrita
  constraint ai_models_validated_needs_evidence check (status <> 'validado' or length(validation_evidence) > 0)
);
create index ai_models_module_idx on public.ai_models (module_key);
create index ai_models_dataset_idx on public.ai_models (dataset_record_id);
create index ai_models_validated_by_idx on public.ai_models (validated_by);

create table public.runs (                               -- experiment runs, entrenamientos, simulaciones
  id text primary key,
  run_type text not null,
  module_key text not null,
  model_id text references public.ai_models (id) on delete set null,
  status text not null default 'pendiente',
  started_at timestamptz not null,
  finished_at timestamptz,
  parameters jsonb not null default '{}'::jsonb,
  result_summary jsonb not null default '{}'::jsonb,
  synced_at timestamptz not null default now()
);
create index runs_type_idx on public.runs (run_type, module_key);
create index runs_model_idx on public.runs (model_id);
create index runs_started_idx on public.runs (started_at desc);

create table public.run_metrics (                        -- métricas numéricas aplanadas para comparar ejecuciones
  run_id text not null references public.runs (id) on delete cascade,
  name text not null,
  value double precision not null,
  primary key (run_id, name)
);
create index run_metrics_name_idx on public.run_metrics (name, value);

create table public.predictions (
  id text primary key,
  run_id text references public.runs (id) on delete set null,
  model_id text references public.ai_models (id) on delete set null,
  territory_id text references public.territories (id) on delete set null,
  target text not null,
  value jsonb not null default '{}'::jsonb,
  uncertainty text not null,
  is_validated boolean not null default false,
  validation_evidence text not null default '',
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index predictions_run_idx on public.predictions (run_id);
create index predictions_model_idx on public.predictions (model_id);
create index predictions_territory_idx on public.predictions (territory_id);

-- ───────────── Validación científica (experimentos, evaluaciones, aprobaciones) ─────────────
create table public.sv_experiments (
  id text primary key,
  title text not null,
  module_key text not null,
  question text not null,
  protocol_text text not null,
  criteria jsonb not null,
  test_region jsonb,
  protocol_sha256 text not null,
  status text not null default 'abierto',
  created_by text references public.profiles (id) on delete set null,
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index sv_experiments_created_by_idx on public.sv_experiments (created_by);

create table public.sv_evaluations (
  id text primary key,
  experiment_id text not null references public.sv_experiments (id) on delete cascade,
  partition text not null check (partition in ('cv', 'test')),
  run_id text references public.runs (id) on delete set null,
  model_ref text not null,
  metrics jsonb not null,
  criteria_met boolean not null,
  criteria_detail jsonb not null,
  protocol_sha256 text not null,
  created_by text references public.profiles (id) on delete set null,
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index sv_evaluations_experiment_idx on public.sv_evaluations (experiment_id);
create index sv_evaluations_run_idx on public.sv_evaluations (run_id);
create index sv_evaluations_created_by_idx on public.sv_evaluations (created_by);

create table public.sv_approvals (
  id text primary key,
  experiment_id text not null references public.sv_experiments (id) on delete cascade,
  evaluation_id text not null references public.sv_evaluations (id) on delete cascade,
  reviewer_id text references public.profiles (id) on delete set null,
  decision text not null check (decision in ('aprobar', 'rechazar')),
  comment text not null default '',
  created_at timestamptz not null,
  synced_at timestamptz not null default now(),
  unique (evaluation_id, reviewer_id)
);
create index sv_approvals_experiment_idx on public.sv_approvals (experiment_id);
create index sv_approvals_reviewer_idx on public.sv_approvals (reviewer_id);

-- ───────────── NEURO 3D: escenarios de simulación ─────────────
create table public.sim_scenarios (
  id text primary key,
  name text not null,
  family_id text not null,
  version integer not null default 1,
  parent_id text references public.sim_scenarios (id) on delete set null,
  kind text,
  dem_record_id text references public.data_records (id) on delete set null,
  start jsonb not null,
  window_half_m double precision not null,
  mode text not null,
  parameters jsonb not null,
  numeric jsonb not null,
  n_trajectories integer not null,
  seed integer not null,
  obstacle_record_ids jsonb not null default '[]'::jsonb,
  barriers jsonb not null default '[]'::jsonb,
  simulated_objects jsonb not null default '[]'::jsonb,
  params_sha256 text not null,
  scientific jsonb not null default '{}'::jsonb,
  status text not null default 'borrador',
  last_run_id text references public.runs (id) on delete set null,
  created_by text references public.profiles (id) on delete set null,
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index sim_scenarios_family_idx on public.sim_scenarios (family_id);
create index sim_scenarios_parent_idx on public.sim_scenarios (parent_id);
create index sim_scenarios_dem_idx on public.sim_scenarios (dem_record_id);
create index sim_scenarios_run_idx on public.sim_scenarios (last_run_id);
create index sim_scenarios_created_by_idx on public.sim_scenarios (created_by);

-- ───────────── Informes, Voice Notes y archivos en Storage ─────────────
create table public.reports (
  id text primary key,
  title text not null,
  module_key text not null default '',
  content_md text not null default '',
  created_by text references public.profiles (id) on delete set null,
  created_at timestamptz not null,
  synced_at timestamptz not null default now()
);
create index reports_created_by_idx on public.reports (created_by);
create index reports_created_idx on public.reports (created_at desc);

create table public.voice_notes (
  id text primary key,
  user_id text references public.profiles (id) on delete cascade,
  title text not null default '',
  body text not null default '',
  language text not null default 'es',
  transcript text,
  transcript_consent boolean not null default false,
  linked_type text check (linked_type in ('data_record', 'event', 'alert', 'run', 'experiment', 'scenario', 'report')),
  linked_id text,
  created_at timestamptz not null,
  synced_at timestamptz not null default now(),
  -- la transcripción solo se guarda con consentimiento explícito
  constraint voice_notes_transcript_consent check (transcript is null or transcript_consent)
);
create index voice_notes_user_idx on public.voice_notes (user_id);
create index voice_notes_link_idx on public.voice_notes (linked_type, linked_id);

create table public.artifacts (                          -- registro de archivos subidos a Storage
  id text primary key,
  bucket text not null,
  path text not null,
  owner_type text not null,                              -- data_record, report, run, scenario, voice_note...
  owner_id text not null,
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  size_bytes bigint not null check (size_bytes >= 0),
  content_type text not null default 'application/octet-stream',
  uploaded_by text references public.profiles (id) on delete set null,
  created_at timestamptz not null default now(),
  unique (bucket, path)
);
create index artifacts_owner_idx on public.artifacts (owner_type, owner_id);
create index artifacts_uploaded_by_idx on public.artifacts (uploaded_by);

create table public.sync_log (                           -- historial de sincronizaciones
  id bigint generated always as identity primary key,
  started_at timestamptz not null,
  finished_at timestamptz not null default now(),
  ok boolean not null,
  tables jsonb not null default '{}'::jsonb,
  error text,
  triggered_by text references public.profiles (id) on delete set null
);
create index sync_log_started_idx on public.sync_log (started_at desc);
create index sync_log_triggered_by_idx on public.sync_log (triggered_by);

-- ───────────── Seguridad: RLS y privilegios ─────────────
-- anon no ve nada; authenticated solo lee (por rol); la escritura es exclusiva del backend.
revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;

do $$
declare t text;
begin
  foreach t in array array['roles','profiles','audit_logs','sources','territories','coordinates','data_records',
    'dataset_versions','sensors','measurements','events','alerts','alert_followups','ai_models','runs',
    'run_metrics','predictions','sv_experiments','sv_evaluations','sv_approvals','sim_scenarios','reports',
    'voice_notes','artifacts','sync_log'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('grant select on public.%I to authenticated', t);
  end loop;

  -- Lector (nivel 1): catálogo, eventos, alertas experimentales, modelos e informes.
  foreach t in array array['roles','sources','territories','coordinates','data_records','dataset_versions',
    'sensors','measurements','events','alerts','alert_followups','ai_models','predictions','reports'] loop
    execute format('create policy %I on public.%I for select to authenticated using ((select private.role_level()) >= 1)',
                   t || '_lector_lee', t);
  end loop;

  -- Analista / investigador (nivel 2): experimentos, ejecuciones, evaluaciones, simulaciones y archivos.
  foreach t in array array['runs','run_metrics','sv_experiments','sv_evaluations','sv_approvals','sim_scenarios',
    'artifacts','sync_log'] loop
    execute format('create policy %I on public.%I for select to authenticated using ((select private.role_level()) >= 2)',
                   t || '_analista_lee', t);
  end loop;
end $$;

create policy audit_logs_admin_lee on public.audit_logs for select to authenticated
  using ((select private.role_level()) >= 3);

create policy profiles_propio_o_admin on public.profiles for select to authenticated
  using (auth_user_id = (select auth.uid()) or (select private.role_level()) >= 3);

create policy voice_notes_propias_o_admin on public.voice_notes for select to authenticated
  using (
    (select private.role_level()) >= 3
    or user_id in (select p.id from public.profiles p where p.auth_user_id = (select auth.uid()))
  );

-- ───────────── Storage: buckets privados (acceso solo vía backend con URL firmada) ─────────────
insert into storage.buckets (id, name, public, file_size_limit) values
  ('datasets',     'datasets',     false, 52428800),
  ('imagenes',     'imagenes',     false, 20971520),
  ('documentos',   'documentos',   false, 20971520),
  ('informes',     'informes',     false, 10485760),
  ('evidencias',   'evidencias',   false, 20971520),
  ('geoespacial',  'geoespacial',  false, 52428800),
  ('simulaciones', 'simulaciones', false, 52428800),
  ('voz',          'voz',          false, 10485760)
on conflict (id) do nothing;
-- Sin políticas sobre storage.objects: anon y authenticated no pueden listar, subir ni descargar.
