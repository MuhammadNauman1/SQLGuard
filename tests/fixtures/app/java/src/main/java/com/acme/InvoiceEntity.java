package com.acme;

import jakarta.persistence.*;

@Entity
@Table(name = "Invoice", schema = "dbo")
public class InvoiceEntity {
    @Id
    private Integer invoiceId;

    @Column(name = "Notes")
    private String remarks;
}
