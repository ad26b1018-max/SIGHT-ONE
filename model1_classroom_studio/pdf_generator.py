"""
Screen-Reader Compatible, High-Legibility PDF Study Guide Generator for Sight One.
Formats spatial descriptions, equations, and practice questions into clean printable/digital notes.
"""

import os
from fpdf import FPDF
from typing import Dict, Any

def sanitize_pdf_text(text: str) -> str:
    """Replace non-latin1 unicode characters with ASCII equivalents to prevent FPDF crashes."""
    if not text:
        return ""
    replacements = {
        "\u2018": "'", "\u2019": "'",
        "\u201c": '"', "\u201d": '"',
        "\u2014": "--", "\u2013": "-",
        "\u2026": "...",
        "\u00b0": " deg",
        "\u03c0": "pi", "\u03b8": "theta",
        "\u00d7": "x", "\u00f7": "/",
        "\u2264": "<=", "\u2265": ">=",
        "\u2260": "!=", "\u2248": "~=",
        "\u221e": "inf", "\u00b1": "+/-"
    }
    cleaned = text
    for char, rep in replacements.items():
        cleaned = cleaned.replace(char, rep)
    # Filter out anything not encodable in latin-1
    return cleaned.encode('latin-1', 'replace').decode('latin-1')

class AccessiblePDF(FPDF):
    def header(self):
        self.set_font('Arial', 'B', 14)
        self.set_text_color(20, 20, 20)
        self.cell(0, 8, 'Sight One -- Accessible Classroom Study Notes', 0, 1, 'C')
        self.set_draw_color(50, 50, 50)
        self.set_line_width(0.4)
        self.line(10, 20, 200, 20)
        self.ln(6)

    def footer(self):
        self.set_y(-15)
        self.set_font('Arial', 'I', 9)
        self.set_text_color(100, 100, 100)
        self.cell(0, 10, f'Page {self.page_no()}', 0, 0, 'C')

def create_accessible_pdf(lesson_data: Dict[str, Any], output_path: str) -> str:
    """
    Generate an accessible, screen-reader optimized PDF study guide.
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    
    pdf = AccessiblePDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    
    title = sanitize_pdf_text(lesson_data.get("lesson_title", "Classroom Lecture Notes"))
    subject = sanitize_pdf_text(lesson_data.get("subject_area", "General Academic"))
    summary = sanitize_pdf_text(lesson_data.get("two_sentence_summary", ""))
    summary_3_5 = sanitize_pdf_text(lesson_data.get("lecture_summary_3_to_5_min", ""))

    # Title & Subject
    pdf.set_font('Arial', 'B', 18)
    pdf.set_text_color(10, 25, 47)
    pdf.multi_cell(0, 10, title)
    
    pdf.set_font('Arial', 'I', 11)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(0, 6, f"Subject: {subject}", 0, 1)
    pdf.ln(4)

    # Core Quick Summary & 3-5 Minute Summary Box
    if summary or summary_3_5:
        pdf.set_fill_color(240, 244, 248)
        pdf.set_font('Arial', 'B', 12)
        pdf.set_text_color(0, 51, 102)
        pdf.cell(0, 8, "Lecture Summary (3 to 5 Minute Study Review):", 0, 1, 'L', fill=True)
        pdf.set_font('Arial', '', 11)
        pdf.set_text_color(30, 30, 30)
        if summary:
            pdf.multi_cell(0, 6, summary, fill=True)
        if summary_3_5 and summary_3_5 != summary:
            pdf.ln(2)
            pdf.multi_cell(0, 6, summary_3_5, fill=True)
        pdf.ln(6)

    # Section 1: Spatial Diagrams
    diagrams = lesson_data.get("spatial_diagrams", [])
    if diagrams:
        pdf.set_font('Arial', 'B', 14)
        pdf.set_text_color(180, 50, 0)
        pdf.cell(0, 8, "1. Spatial Diagram Walkthroughs (Mental Map)", 0, 1)
        pdf.ln(2)

        for idx, d in enumerate(diagrams, 1):
            d_name = sanitize_pdf_text(d.get("diagram_name", f"Diagram {idx}"))
            d_overview = sanitize_pdf_text(d.get("spatial_overview", ""))
            d_steps = d.get("clock_step_by_step", [])
            d_tactile = sanitize_pdf_text(d.get("tactile_mental_walkthrough", ""))

            pdf.set_font('Arial', 'B', 12)
            pdf.set_text_color(20, 20, 20)
            pdf.cell(0, 6, f"Figure {idx}: {d_name}", 0, 1)

            if d_overview:
                pdf.set_font('Arial', 'I', 10)
                pdf.set_text_color(60, 60, 60)
                pdf.multi_cell(0, 5, f"Canvas Overview: {d_overview}")
                pdf.ln(2)

            if d_steps:
                pdf.set_font('Arial', 'B', 10)
                pdf.set_text_color(40, 40, 40)
                pdf.cell(0, 5, "Clock-Face Breakdown:", 0, 1)
                pdf.set_font('Arial', '', 10)
                for step in d_steps:
                    pdf.multi_cell(0, 5, f"  * {sanitize_pdf_text(step)}")
                pdf.ln(2)

            if d_tactile:
                pdf.set_font('Arial', 'I', 10)
                pdf.set_text_color(0, 102, 102)
                pdf.multi_cell(0, 5, f"Tactile Mental Tracing: {d_tactile}")
                pdf.ln(4)

    # Section 2: Formulas & Definitions
    formulas = lesson_data.get("formulas_and_definitions", [])
    if formulas:
        pdf.set_font('Arial', 'B', 14)
        pdf.set_text_color(0, 102, 153)
        pdf.cell(0, 8, "2. Spoken Formulas & Definitions", 0, 1)
        pdf.ln(2)

        for idx, f_item in enumerate(formulas, 1):
            concept = sanitize_pdf_text(f_item.get("concept_name", f"Concept {idx}"))
            written = sanitize_pdf_text(f_item.get("written_notation", ""))
            spoken = sanitize_pdf_text(f_item.get("spoken_accessible_form", ""))
            vars_list = f_item.get("variable_breakdown", [])

            pdf.set_font('Arial', 'B', 11)
            pdf.set_text_color(20, 20, 20)
            pdf.cell(0, 6, f"{concept}:  {written}", 0, 1)

            if spoken:
                pdf.set_font('Arial', 'I', 10)
                pdf.set_text_color(0, 100, 0)
                pdf.multi_cell(0, 5, f"Spoken Form: \"{spoken}\"")

            if vars_list:
                pdf.set_font('Arial', '', 9)
                pdf.set_text_color(70, 70, 70)
                for v in vars_list:
                    pdf.multi_cell(0, 4, f"   - {sanitize_pdf_text(v)}")
            pdf.ln(3)

    # Section 3: Practice & Review Quiz
    quiz = lesson_data.get("quiz_questions", [])
    if quiz:
        pdf.ln(2)
        pdf.set_font('Arial', 'B', 14)
        pdf.set_text_color(128, 0, 128)
        pdf.cell(0, 8, "3. Review & Audio Comprehension Quiz", 0, 1)
        pdf.ln(2)

        for idx, q in enumerate(quiz, 1):
            q_text = sanitize_pdf_text(q.get("question", ""))
            options = q.get("options", [])
            answer = sanitize_pdf_text(q.get("correct_answer", ""))
            expl = sanitize_pdf_text(q.get("audio_explanation", ""))

            pdf.set_font('Arial', 'B', 10)
            pdf.set_text_color(20, 20, 20)
            pdf.multi_cell(0, 5, f"Q{idx}: {q_text}")
            
            pdf.set_font('Arial', '', 9)
            pdf.set_text_color(50, 50, 50)
            for opt in options:
                pdf.multi_cell(0, 4, f"   {sanitize_pdf_text(opt)}")
                
            pdf.set_font('Arial', 'I', 9)
            pdf.set_text_color(0, 102, 0)
            pdf.multi_cell(0, 4, f"Answer: {answer}")
            if expl:
                pdf.multi_cell(0, 4, f"Explanation: {expl}")
            pdf.ln(3)

    pdf.output(output_path, 'F')
    return output_path
