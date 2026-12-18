        pragma nodollarlocal,6809
        include "dp.inc"
        setdp $00
        org $E000
core_entry
        bra core_entry
        ifdef PHASE3
P3_CORE_HELPERS equ 1
        include "phase3_fuse_cache.inc"
        include "phase3_poster_cache.inc"
; Carry identifies open-empty poses that still need the transparent trim.
PHASE3_OPEN_OVERLAY
        tsta
        beq phase3_overlay_yes
        cmpa #35
        beq phase3_overlay_yes
        cmpa #43
        beq phase3_overlay_yes
phase3_overlay_no
        andcc #$FE
        rts
phase3_overlay_yes
        orcc #1
        rts
; Select both sides of a wrapped RAM-row copy once per band. Y points to
; the resident width table; row copies never change the shared clip geometry.
PHASE3_ATOMIC_SETUP
        ldx COMP_DST
        tfr x,d
        addb CLIP_WIDTH
        bcc phase3_atomic_linear
        tfr x,d
        negb
        stb P3_CHAIN+10
        lda CLIP_WIDTH
        pshs b
        suba ,s+
        sta P3_CHAIN+11
        bra phase3_atomic_copies
phase3_atomic_linear
        lda CLIP_WIDTH
        sta P3_CHAIN+10
        clr P3_CHAIN+11
phase3_atomic_copies
        ldb P3_CHAIN+10
        lslb
        ldd b,y
        std P3_CHAIN+12
        ldb P3_CHAIN+11
        lslb
        ldd b,y
        std P3_CHAIN+14
        rts
PHASE3_ATOMIC_COPY
        ldx COMP_DST
        ldu #SPRITE_ROW_BUFFER
        ldb CLIP_LEFT
        leau b,u
        jsr [P3_CHAIN+12]
        tst P3_CHAIN+11
        beq phase3_atomic_advance
        ldb P3_CHAIN+10
        leau b,u
        tfr x,d
        clrb
        tfr d,x
        jsr [P3_CHAIN+14]
        ldx COMP_DST
phase3_atomic_advance
        bra p3_next_row
        include "phase3_address.s"
        include "hud_phase3.s"
        include "lifecycle.s"
        include "phase3_feedback.s"
        include "phase3_teller.s"
        include "phase3_posters.s"
        include "phase3_hud.inc"
        ifdef PHASE5
        include "phase5_screens.inc"
        else
        include "phase3_screens.inc"
        endc
        else
        ifdef PHASE2
        include "phase2_alpha.inc"
        endc
        endc
core_used_end
        ifdef PHASE3
        fill $00,$FEF4-*
        jmp P3_FIRQ_VECTOR
        endc
        fill $00,$FEF7-*
        jmp $FE00
        ifdef PHASE3
        fill $00,$FFF6-*
        else
        fill $00,$FFF8-*
        endc
        ifdef PHASE3
        fdb $FEF4,IRQ_VECTOR,0,0,0
        else
        fdb IRQ_VECTOR,0,0,0
        endc
