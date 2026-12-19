package com.example.models;

import javax.persistence.*;

@Entity
@Table(name = "users")
public class User {
    @Id
    private Integer id;
    private String username;
    private String legacyFax;
}
