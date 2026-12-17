        ifdef PHASE3
hud_draw
        jmp HUD_PHASE3_DRAW
hud_draw_strip
        jmp HUD_PHASE3_STRIP
        else
; Three independent cached cells per door, independently for A and B.
hud_draw
        lda #4
        bra hud_budget
hud_draw_strip
        lda #1
hud_budget
        sta HUD_BUDGET
        ldx #OWNER_HUD_A
        tst BACK_OWNER
        beq hud_owner
        ldx #OWNER_HUD_B
hud_owner
        lda HUD_INDEX
        ldb #3
        mul
        leax d,x
        stx HUD_CACHE
hud_door
        clr HUD_CHANGED
        lda HUD_INDEX
        ldx #HUD_DOOR_X_BYTES
        lda a,x
        sta HUD_X
        lda HUD_INDEX
        suba ACTIVE_DOOR_BASE
        bpl hud_active_mod
        adda #12
hud_active_mod
        cmpa #3
        blo hud_active
        clra
        bra hud_number
hud_active
        lda #1
hud_number
        ldb HUD_INDEX
        lslb
        pshs b
        adda ,s+
        ldb #HUD_NUMBER_Y
        lbsr hud_cell
        lda HUD_INDEX
        ldb #DOOR_STATE_BYTES
        mul
        ldx #DOOR_STATE
        leax d,x
        pshs x
        lda 7,x
        anda #1
        adda #PHASE2_HUD_BOX_EMPTY
        ldb #HUD_BOX_Y
        lbsr hud_cell
        puls x
        lda 16,x
        adda #PHASE2_HUD_WARNING_00
        ldb #HUD_WARNING_Y
        lbsr hud_cell
        inc HUD_INDEX
        lda HUD_INDEX
        cmpa #12
        bhs hud_finished
        tst HUD_CHANGED
        beq hud_door
        dec HUD_BUDGET
        bne hud_door
        orcc #1
        rts
hud_finished
        clr HUD_INDEX
        ldd #0
        tst BACK_OWNER
        bne hud_clean_b
        std HUD_DIRTY_A
        andcc #$FE
        rts
hud_clean_b
        std HUD_DIRTY_B
        andcc #$FE
        rts
hud_cell
        stb HUD_Y
        ldx HUD_CACHE
        cmpa ,x
        beq hud_skip
        sta ,x
        inc HUD_CHANGED
        ldb #8
        mul
        ldx #PHASE2_HUD_TABLE
        leax d,x
        lda ,x
        sta GIME_PAR+5
        ldu 1,x
        lda HUD_Y
        ldb #128
        mul
        addd #$2000
        addb HUD_X
        adca #0
        tfr d,x
        ldb #16
hud_row
        pshs b
        ldd ,u++
        std ,x
        ldd ,u++
        std 2,x
        ldd ,u++
        std 4,x
        ldd ,u++
        std 6,x
        leax 128,x
        puls b
        decb
        bne hud_row
hud_skip
        ldx HUD_CACHE
        leax 1,x
        stx HUD_CACHE
        rts
        endc
