
from pathlib import Path

from django import forms

from .models import CustomerDocument


class CustomerDocumentUploadForm(forms.ModelForm):

    class Meta:
        model = CustomerDocument
        fields = [
            "title",
            "document_type",
            "file",
            "description",
        ]

        widgets = {
            "title": forms.TextInput(attrs={
                "class": "w-full rounded-xl border border-slate-300 px-4 py-3",
                "placeholder": "e.g. Blood Test Report",
            }),

            "document_type": forms.Select(attrs={
                "class": "w-full rounded-xl border border-slate-300 px-4 py-3",
            }),

            "file": forms.ClearableFileInput(attrs={
                "class": "w-full rounded-xl border border-slate-300 px-4 py-3",
                "accept": ".pdf,.jpg,.jpeg,.png",
            }),

            "description": forms.Textarea(attrs={
                "class": "w-full rounded-xl border border-slate-300 px-4 py-3",
                "rows": 3,
                "placeholder": "Optional notes about this document",
            }),
        }

    def clean_title(self):
        title = self.cleaned_data["title"].strip()

        if not title:
            raise forms.ValidationError("Document title is required.")

        return title

    def clean_file(self):
        uploaded_file = self.cleaned_data.get("file")

        if uploaded_file:
            filename = Path(uploaded_file.name).name

            if len(filename) > 255:
                raise forms.ValidationError("Filename is too long.")

        return uploaded_file
