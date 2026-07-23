{{- define "savora-agent.name" -}}
{{- .Values.nameOverride | default .Chart.Name -}}
{{- end -}}

{{- define "savora-agent.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{ .Values.fullnameOverride }}
{{- else -}}
{{- .Release.Name -}}
{{- end -}}
{{- end -}}

{{- define "savora-agent.labels" -}}
app.kubernetes.io/name: {{ include "savora-agent.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/part-of: savora
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "savora-agent.selectorLabels" -}}
app.kubernetes.io/name: {{ include "savora-agent.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}
