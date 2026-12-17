; Idle frames update both patches; moving frames update one and stamp the
; entering sliver before its existing VBLANK publication with HOFF.
PHASE3_TELLER
        clr TELLER_PHASE
        clr TELLER_CLIP_MIN
        lda #112
        sta TELLER_CLIP_MAX
        tst TELLER_STEP
        beq teller_begin
        lda GAME_TICK+1
        anda #1
        sta TELLER_PHASE
        lda SCROLL_DIR
        bmi teller_left_margin
        lda #110
        sta TELLER_CLIP_MAX
        bra teller_begin
teller_left_margin
        lda #2
        sta TELLER_CLIP_MIN
teller_begin
        ldd #36
        std TELLER_WORLD
        lda #4
        sta P3_COUNTER
teller_find
        ldd TELLER_WORLD
        subd SCROLL_BYTE
        cmpd #-24
        bge teller_position
        addd #432
teller_position
        cmpd #-24
        lblt teller_next
        cmpd #112
        lbge teller_next
        std TELLER_LOCAL
        tst TELLER_EVENT
        beq teller_tick
        clr TELLER_EVENT
        ldd TELLER_OPEN_WORLD
        subd TELLER_WORLD
        subd #12
        cmpd #216
        blt teller_event_wrap
        subd #432
teller_event_wrap
        cmpd #-216
        bgt teller_event_direction
        addd #432
teller_event_direction
        beq teller_tick
        lda #PHASE3_HUD_TELLER_HEAD_LEFT
        tstb
        bmi teller_event_left
        lda #PHASE3_HUD_TELLER_HEAD_RIGHT
teller_event_left
        sta TELLER_LOOK
        lda GAME_TICK+1
        anda #15
        adda #48
        sta TELLER_TIMER
teller_tick
        tst TELLER_PHASE
        bne teller_hand
        lda #PHASE3_HUD_TELLER_HEAD_CENTER
        tst TELLER_TIMER
        beq teller_head_ready
        lda TELLER_LOOK
teller_head_ready
        sta TELLER_HEAD_ID
        ldb #176
        bra teller_patch
teller_hand
        lda #PHASE3_HUD_TELLER_HAND_0
        ldb GAME_TICK+1
        bitb #8
        beq teller_hand_ready
        inca
teller_hand_ready
        sta TELLER_HAND_ID
        ldb #184
teller_patch
        stb FEEDBACK_VALUE
        ldb #8
        mul
        ldu #PHASE3_HUD_TABLE
        leau d,u
        lda ,u
        sta GIME_PAR+5
        ldu 1,u
        ldd TELLER_LOCAL
        addd #8
        pshs d
        lda FEEDBACK_VALUE
        cmpa #176
        puls d
        beq teller_clip
        addd #8
teller_clip
        cmpd #-7
        lblt teller_patch_done
        tsta
        bpl teller_clip_positive
        negb
        leau b,u
        lda #8
        pshs b
        suba ,s+
        sta CLIP_WIDTH
        clrb
        bra teller_clip_min
teller_clip_positive
        cmpb TELLER_CLIP_MAX
        lbhs teller_patch_done
        lda #8
        sta CLIP_WIDTH
teller_clip_min
        cmpb TELLER_CLIP_MIN
        bhs teller_clip_right
        lda TELLER_CLIP_MIN
        pshs b
        suba ,s+
        leau a,u
        pshs a
        lda CLIP_WIDTH
        suba ,s+
        lble teller_patch_done
        sta CLIP_WIDTH
        ldb TELLER_CLIP_MIN
teller_clip_right
        tfr b,a
        adda CLIP_WIDTH
        cmpa TELLER_CLIP_MAX
        bls teller_destination
        lda TELLER_CLIP_MAX
        pshs b
        suba ,s+
        lble teller_patch_done
        sta CLIP_WIDTH
teller_destination
        addb #8
        addb RING_BYTE
        lda FEEDBACK_VALUE
        lbsr p3_address
        lda #16
        sta P3_ROW
teller_patch_row
        jsr [RING_COPY_PTR]
        leau 8,u
        lbsr p3_next_row
        dec P3_ROW
        bne teller_patch_row
teller_patch_done
        tst TELLER_STEP
        bne teller_slivers
        lda FEEDBACK_VALUE
        cmpa #176
        lbeq teller_hand
        bra teller_record
teller_slivers
        lda #176
        sta FEEDBACK_VALUE
        ldy #SLIVER_BUFFER+240
        lda TELLER_HEAD_ID
        lbsr teller_sliver
        lda #184
        sta FEEDBACK_VALUE
        ldy #SLIVER_BUFFER+256
        lda TELLER_HAND_ID
        lbsr teller_sliver
teller_record
        ldd GAME_TICK
        std TELLER_DRAW_TICK
teller_next
        ldd TELLER_WORLD
        addd #108
        std TELLER_WORLD
        dec P3_COUNTER
        lbne teller_find
        rts

teller_sliver
        tsta
        lbeq teller_sliver_done
        pshs a,y
        ldd SLIVER_WORLD
        subd TELLER_WORLD
        subd #8
        pshs d
        lda FEEDBACK_VALUE
        cmpa #176
        puls d
        beq teller_sliver_normal
        subd #8
teller_sliver_normal
        cmpd #-1
        bne teller_sliver_wrap
        clr FEEDBACK_UNITS
        lda #6
        sta P3_WIDTH
        bra teller_sliver_source
teller_sliver_wrap
        bpl teller_sliver_test
        addd #432
teller_sliver_test
        cmpd #8
        bhs teller_sliver_discard
        stb FEEDBACK_UNITS
        lda #8
        sta P3_WIDTH
        cmpb #7
        bne teller_sliver_source
        dec P3_WIDTH
teller_sliver_source
        puls a,y
        pshs y
        ldb #8
        mul
        ldu #PHASE3_HUD_TABLE
        leau d,u
        lda ,u
        sta GIME_PAR+5
        ldu 1,u
        ldb FEEDBACK_UNITS
        leau b,u
        puls y
        lda P3_WIDTH
        cmpa #6
        bne teller_sliver_rows
        leay 1,y
teller_sliver_rows
        lda #16
        sta P3_ROW
teller_sliver_row
        lda ,u
        sta ,y
        lda P3_WIDTH
        cmpa #8
        bne teller_sliver_next
        lda 1,u
        sta 1,y
teller_sliver_next
        leau 8,u
        leay 2,y
        dec P3_ROW
        bne teller_sliver_row
        rts
teller_sliver_discard
        puls a,y
teller_sliver_done
        rts
