# System overview — AI-assisted TikZ illustration

**Tool:** OpenAI ChatGPT  
**Date:** 18 December 2026  
**Purpose:** Redesign the presentation of the experimental system in Figure 4.1 of *Embedded AI in constrained communication environments*.

## Original prompt

> Can you make a graphic from your recommendations?

## Context

The prompt followed a discussion of the author's [original TikZ diagram](original_diagram.tex). The following is a summary, not a verbatim transcript.

The author asked whether an illustrated system overview would help readers. ChatGPT recommended keeping the triangular arrangement of edge device, receiver and laptop, replacing the plain boxes with schematic hardware illustrations, and distinguishing the constrained LoRa path from the wired experimental connections. It also suggested omitting serial settings and database details.

## Generated output

ChatGPT produced [editable TikZ source](generated_diagram.tex) based on the supplied diagram. The illustrations are schematic and do not document physical pin assignments. The generated source is archived here separately from any subsequent thesis edits.

![System diagram showing the wireless path between the edge device and receiver and their wired connections to the laptop](preview.png)

To render the generated figure, run `pdflatex generated_diagram.tex` in this directory with TikZ and the standalone class installed. The original source is a figure fragment for inclusion in a LaTeX document with TikZ and the positioning, calc and arrows.meta libraries.
