{{- define "calibration-drift.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "calibration-drift.labels" -}}
app.kubernetes.io/name: {{ include "calibration-drift.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end -}}

{{- define "calibration-drift.selectorLabels" -}}
app.kubernetes.io/name: {{ include "calibration-drift.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "calibration-drift.mlflowUrl" -}}
http://{{ .Release.Name }}-mlflow:{{ .Values.mlflow.port }}
{{- end -}}

{{/*
The image reference. A digest is immutable, so it is used whenever CI has
pinned one (ADR-0008). The tag is a fallback for a chart that has never
been pinned.
*/}}
{{- define "calibration-drift.image" -}}
{{- if .Values.image.digest -}}
{{ .Values.image.repository }}@{{ .Values.image.digest }}
{{- else -}}
{{ .Values.image.repository }}:{{ .Values.image.tag }}
{{- end -}}
{{- end -}}

{{/*
A digest never changes, so a cached copy is always the right image. A tag
can move, so an unpinned chart must pull every time or a node keeps
running whatever it cached first (the fault ADR-0008 records).
*/}}
{{- define "calibration-drift.imagePullPolicy" -}}
{{- if .Values.image.digest -}}IfNotPresent{{- else -}}Always{{- end -}}
{{- end -}}
